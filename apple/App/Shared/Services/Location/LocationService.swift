import Foundation
import HubAPI
import HubCore

#if os(iOS)
    import CoreLocation
    import UIKit
#endif

/// Tells the hub where the iPhone is. Off by default; `DeviceSettings.shareLocation` turns it
/// on, after the "Toujours" authorization, and turning it off deletes what the hub kept. macOS
/// has none of this: the service is inert there.
///
/// With sharing on, always: iOS's significant location changes (a few hundred metres, cell
/// towers, no GPS), its visits (an arrival and a departure, with their times) and the
/// boundaries of the zones the hub names (`GET /location/zones`, at most 20). All three wake
/// the app in the background, even after the system ended it, and cost next to nothing.
///
/// « Suivi régulier » (`DeviceSettings.regularTracking`, off by default) adds Core Location's
/// standard updates in the background: a position every 100 m or so, at about a hundred metres'
/// accuracy (Wi-Fi and cell towers more than GPS), so short trips show in the history and a
/// lost phone has a recent last position. iOS pauses them once the phone stands still; a
/// 150 m region around where it stopped, a departure visit or a significant change starts them
/// again. Chosen over `CLLocationUpdate.liveUpdates`: those give no distance filter nor accuracy
/// to lower (about one GPS fix a second while moving), and a relaunch after termination comes
/// from the same three wake-ups either way, which restart the updates (`arm`).
///
/// Every report goes through a `LocationOutbox` kept on the device: one that fails (the Wi-Fi
/// dropping as the user leaves home, the hub restarting) stays queued and is sent again at the
/// next event, when the app comes to the foreground, or after a short wait; Réglages shows the
/// failure and the count waiting.
@Observable @MainActor
final class LocationService: NSObject {
    enum Authorization: Sendable {
        case notAsked, whenInUse, always, denied
    }

    private(set) var authorization: Authorization = .notAsked
    private(set) var zoneCount = 0
    /// When the hub last took a report from this iPhone.
    private(set) var lastSentAt: Date?
    /// Why the last report did not reach the hub; nil once one goes through.
    private(set) var lastFailure: APIError?
    /// What Core Location reported as wrong (monitoring refused, no location).
    private(set) var lastSystemError: String?
    /// Reports waiting to be sent.
    private(set) var pendingCount = 0

    @ObservationIgnored private weak var model: AppModel?
    @ObservationIgnored private var outbox = LocationOutboxStorage.load()
    @ObservationIgnored private var flushing = false
    @ObservationIgnored private var failures = 0
    @ObservationIgnored private var retry: Task<Void, Never>?
    #if os(iOS)
        @ObservationIgnored private var manager: CLLocationManager?
        @ObservationIgnored private var activation: (any NSObjectProtocol)?
        /// When the app last asked for a fresh position (`requestFresh`).
        @ObservationIgnored private var freshAskedAt: Date?
        /// The answer to that request has not come yet: the next fix is it.
        @ObservationIgnored private var freshPending = false
        /// Standard updates are running (regular tracking on, not paused by iOS).
        @ObservationIgnored private var updating = false
        /// Waiting for the next fix: the hub's request for a position (`locate`).
        @ObservationIgnored private var fixWaiters: [UUID: CheckedContinuation<LocationFix?, Never>] = [:]
    #endif

    /// What iOS lets a background push run, about 30 s: the fix gets most of it, the answer the rest.
    nonisolated static let locateFixSeconds: Double = 20

    /// The region that starts regular tracking again once the phone leaves where it stopped.
    nonisolated static let fenceID = "lineup.regular-tracking.fence"
    nonisolated static let fenceRadius: Double = 150
    nonisolated static let trackingDistance: Double = 100

    override init() {
        super.init()
        lastSentAt = LocationOutboxStorage.lastSentAt()
        pendingCount = outbox.pendingCount
    }

    func start(model: AppModel) {
        self.model = model
        #if os(iOS)
            guard model.settings.device.shareLocation, case .paired = model.pairing else { return }
            arm()
            watchActivation()
            Task { await flush() }
        #endif
    }

    /// Stops listening in this process; the regions iOS monitors stay registered, so a
    /// relaunch in the background still gets the crossings.
    func stop() {
        #if os(iOS)
            manager?.delegate = nil
            manager = nil
            updating = false
            if let activation { NotificationCenter.default.removeObserver(activation) }
            activation = nil
        #endif
        retry?.cancel()
        retry = nil
        model = nil
    }

    /// Regular tracking is wanted and allowed: sharing on, the switch on, "Toujours" given.
    var tracksRegularly: Bool {
        guard let model, model.settings.device.shareLocation, model.settings.device.regularTracking else { return false }
        return authorization == .always
    }

    /// The toggle: on asks for "Toujours" (a system prompt, after When in use), then arms;
    /// off disarms, forgets what waits to be sent and deletes the position kept on the hub.
    func setSharing(_ on: Bool) {
        guard let model else { return }
        model.settings.updateDevice { $0.shareLocation = on }
        #if os(iOS)
            if on {
                arm()
                watchActivation()
                askAlways()
            } else {
                if let manager {
                    manager.stopUpdatingLocation()
                    manager.stopMonitoringVisits()
                    manager.stopMonitoringSignificantLocationChanges()
                    manager.allowsBackgroundLocationUpdates = false
                    for region in manager.monitoredRegions { manager.stopMonitoring(for: region) }
                }
                stop()
                self.model = model
                zoneCount = 0
                outbox = LocationOutbox()
                save()
                lastFailure = nil
                Task { _ = try? await model.repository.client.send(Routes.Location.forget()) }
            }
        #endif
    }

    /// « Suivi régulier »: on asks for "Toujours" when it is not given yet, then starts the
    /// updates; off stops them. Either way a fresh position goes to the hub at once, so it knows
    /// whether to watch for a lost phone.
    func setRegularTracking(_ on: Bool) {
        guard let model else { return }
        model.settings.updateDevice { $0.regularTracking = on }
        #if os(iOS)
            if on { askAlways() }
            applyTracking()
            requestFresh(force: true)
        #endif
    }

    /// The hub's silent push: it has not heard from this iPhone for a while (hub_lost_phone.py).
    /// Answering, with a position when iOS gives one, is enough to tell it the phone is fine.
    func ping() async {
        #if os(iOS)
            guard let model, model.settings.device.shareLocation else { return }
            requestFresh(force: true)
            await refreshZones()
        #endif
        await flush()
    }

    /// The hub's silent push asking where the iPhone is (a departure it is unsure of, hub_locate.py):
    /// one fresh fix, sent at once with the request's id. Only an iPhone with sharing on and
    /// "Toujours" answers; without them, or without a fix in time, nothing is sent and the hub
    /// decides without it.
    func locate(request: String) async {
        #if os(iOS)
            guard let model, model.settings.device.shareLocation, case .paired = model.pairing,
                UIDevice.current.userInterfaceIdiom == .phone, manager != nil, authorization == .always
            else { return }
            let background = UIApplication.shared.beginBackgroundTask(withName: "location-locate")
            defer { if background != .invalid { UIApplication.shared.endBackgroundTask(background) } }
            guard let found = await nextFix() else { return }
            var answer = outgoing(found)
            answer.request = request
            do throws(APIError) {
                _ = try await model.repository.client.send(Routes.Location.update(answer))
                outbox.noteSent(found)
                save()
                lastSentAt = model.repository.now()
                LocationOutboxStorage.setLastSentAt(lastSentAt)
                lastFailure = nil
            } catch {
                // Too late for the request now; the position still goes the usual way.
                lastFailure = error
                await received(found)
            }
        #endif
    }

    /// "Réessayer" in Réglages, and every chance the app gets: sends what waits, in order.
    func flush() async {
        retry?.cancel()
        retry = nil
        guard !flushing, let model, case .paired = model.pairing, !outbox.isEmpty else { return }
        flushing = true
        defer { flushing = false }
        #if os(iOS)
            // A region crossing wakes the app for a few seconds only: ask for the time to finish.
            let background = UIApplication.shared.beginBackgroundTask(withName: "location-report")
            defer { if background != .invalid { UIApplication.shared.endBackgroundTask(background) } }
        #endif
        while let report = outbox.next {
            do throws(APIError) {
                switch report {
                case .transition(var crossing):
                    crossing.position = crossing.position.map { outgoing($0) }
                    _ = try await model.repository.client.send(Routes.Location.transition(crossing))
                case .fix(let fix), .visit(let fix):
                    _ = try await model.repository.client.send(Routes.Location.update(outgoing(fix)))
                }
                settle(report, .sent)
                lastSentAt = model.repository.now()
                LocationOutboxStorage.setLastSentAt(lastSentAt)
                lastFailure = nil
                failures = 0
            } catch {
                let outcome = LocationOutbox.Outcome(error)
                settle(report, outcome)
                if outcome != .sent { lastFailure = error }
                if outcome == .failed {
                    scheduleRetry()
                    return
                }
            }
        }
    }

    private func outgoing(_ fix: LocationFix) -> LocationFix {
        #if os(iOS)
            let level = Double(UIDevice.current.batteryLevel)
            return outbox.outgoing(fix, tracking: tracksRegularly ? .regular : .light, battery: level >= 0 ? level : nil)
        #else
            return outbox.outgoing(fix, tracking: nil, battery: nil)
        #endif
    }

    private func settle(_ report: LocationOutbox.Report, _ outcome: LocationOutbox.Outcome) {
        outbox.settle(report, outcome)
        save()
    }

    private func save() {
        LocationOutboxStorage.save(outbox)
        pendingCount = outbox.pendingCount
    }

    /// 30 s, 1 min, 2 min… up to 15 min, while the app runs; a suspended app tries again at
    /// its next wake-up instead.
    private func scheduleRetry() {
        failures += 1
        let delay = min(30 * Double(1 << min(failures - 1, 5)), 900)
        retry = Task { [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            guard !Task.isCancelled else { return }
            await self?.flush()
        }
    }

    #if os(iOS)
        private func arm() {
            let manager = self.manager ?? CLLocationManager()
            self.manager = manager
            manager.delegate = self
            manager.pausesLocationUpdatesAutomatically = true
            UIDevice.current.isBatteryMonitoringEnabled = true
            authorization = Self.authorization(of: manager.authorizationStatus)
            guard authorization == .always || authorization == .whenInUse else { return }
            manager.startMonitoringSignificantLocationChanges()
            manager.startMonitoringVisits()
            applyTracking()
            requestFresh()
            Task { await self.refreshZones() }
        }

        private func askAlways() {
            let manager = self.manager ?? CLLocationManager()
            if manager.authorizationStatus == .notDetermined {
                manager.requestWhenInUseAuthorization()
            } else if manager.authorizationStatus == .authorizedWhenInUse {
                manager.requestAlwaysAuthorization()
            }
        }

        /// Starts or stops the standard updates as regular tracking wants them. Background
        /// updates are allowed only while it is on: the `location` background mode serves it alone.
        private func applyTracking() {
            guard let manager else { return }
            if tracksRegularly {
                manager.allowsBackgroundLocationUpdates = true
                // The blue pill in the status bar while updates run: the user sees that Lineup is
                // following them and can stop it from there (Apple's guidance for background updates).
                manager.showsBackgroundLocationIndicator = true
                manager.distanceFilter = Self.trackingDistance
                manager.desiredAccuracy = kCLLocationAccuracyHundredMeters
                manager.activityType = .other
                manager.pausesLocationUpdatesAutomatically = true
                if !updating {
                    manager.startUpdatingLocation()
                    updating = true
                }
            } else {
                manager.stopUpdatingLocation()
                updating = false
                manager.allowsBackgroundLocationUpdates = false
                manager.distanceFilter = kCLDistanceFilterNone
                manager.desiredAccuracy = kCLLocationAccuracyBest
                stopFence()
            }
        }

        /// iOS paused the updates (the phone stands still): a region around here starts them
        /// again as soon as the phone leaves it.
        private func paused(at location: CLLocation?) {
            updating = false
            guard tracksRegularly, let manager, let location else { return }
            let fence = CLCircularRegion(center: location.coordinate, radius: Self.fenceRadius, identifier: Self.fenceID)
            fence.notifyOnEntry = false
            fence.notifyOnExit = true
            manager.startMonitoring(for: fence)
        }

        /// The phone moves again (it left the fence, a departure visit, a significant change).
        private func resume() {
            stopFence()
            guard tracksRegularly, let manager, !updating else { return }
            manager.startUpdatingLocation()
            updating = true
        }

        private func stopFence() {
            guard let manager else { return }
            for region in manager.monitoredRegions where region.identifier == Self.fenceID {
                manager.stopMonitoring(for: region)
            }
        }

        private func watchActivation() {
            guard activation == nil else { return }
            let name = UIApplication.didBecomeActiveNotification
            activation = NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    self.requestFresh()
                    Task {
                        await self.flush()
                        await self.refreshZones()
                    }
                }
            }
        }

        /// One current position while the app is in front, at most every 5 minutes. Significant
        /// changes alone leave the hub with the fix iOS had cached when monitoring started, and
        /// nothing newer until the iPhone moves several hundred metres: a day at home reads as a
        /// position many hours old. `force` asks now, in the background too ("Toujours" given):
        /// the switch of regular tracking, the hub's ping. The answer comes through
        /// `didUpdateLocations` as `.manual`.
        private func requestFresh(force: Bool = false) {
            guard let manager, authorization == .always || authorization == .whenInUse else { return }
            let active = UIApplication.shared.applicationState == .active
            guard active || (force && authorization == .always) else { return }
            let now = Date.now
            if !force, let freshAskedAt, now.timeIntervalSince(freshAskedAt) < 300 { return }
            freshAskedAt = now
            freshPending = true
            manager.requestLocation()
        }

        /// The next fix Core Location gives after a request made now, nil when none comes within
        /// `locateFixSeconds` (or Core Location fails).
        private func nextFix() async -> LocationFix? {
            let token = UUID()
            return await withCheckedContinuation { continuation in
                fixWaiters[token] = continuation
                requestFresh(force: true)
                Task { [weak self] in
                    try? await Task.sleep(for: .seconds(Self.locateFixSeconds))
                    self?.fixWaiters.removeValue(forKey: token)?.resume(returning: nil)
                }
            }
        }

        /// Hands a fix to whoever waits for one; whether someone did.
        private func answerWaiters(with fix: LocationFix?) -> Bool {
            guard !fixWaiters.isEmpty else { return false }
            let waiting = fixWaiters.values
            fixWaiters = [:]
            for continuation in waiting { continuation.resume(returning: fix) }
            return true
        }

        /// The first fix after a request is its answer; any other comes from regular tracking's
        /// updates while they run, else from a significant change.
        private func source(of fix: LocationFix) -> LocationSource {
            if freshPending, let freshAskedAt, fix.recordedAt >= freshAskedAt.addingTimeInterval(-1) {
                freshPending = false
                return .manual
            }
            return updating ? .continuous : .significant
        }

        /// Monitors the hub's zones (the device's limit is 20, one less while regular tracking
        /// keeps a fence). A region already monitored with the same centre and radius is left
        /// alone: registering it again resets its state, and a crossing iOS was about to deliver
        /// (the app relaunched in the background by a significant change, say) would be lost.
        /// Then asks each region's state, which is how crossings are found (`didDetermineState`).
        /// The hub's answer also says which sources it takes.
        func refreshZones() async {
            guard let model, let manager, case .paired = model.pairing else { return }
            do throws(APIError) {
                let answer = try await model.repository.client.send(Routes.Location.zones())
                let room = tracksRegularly ? 19 : 20
                let zones = Array(answer.zones.prefix(room))
                let wanted = Dictionary(zones.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
                var kept = Set<String>()
                for region in manager.monitoredRegions where region.identifier != Self.fenceID {
                    if let circle = region as? CLCircularRegion, let zone = wanted[region.identifier],
                        Self.matches(circle, zone, in: manager)
                    {
                        kept.insert(zone.id)
                    } else {
                        manager.stopMonitoring(for: region)
                    }
                }
                for zone in zones where !kept.contains(zone.id) {
                    manager.startMonitoring(for: Self.region(for: zone, in: manager))
                }
                for zone in zones { manager.requestState(for: Self.region(for: zone, in: manager)) }
                outbox.keepZones(Set(wanted.keys))
                if let sources = answer.sources { outbox.sources = Set(sources) }
                save()
                zoneCount = zones.count
            } catch {
                if LocationOutbox.Outcome(error) == .failed { lastFailure = error }
            }
        }

        private static func region(for zone: LocationZone, in manager: CLLocationManager) -> CLCircularRegion {
            let region = CLCircularRegion(
                center: CLLocationCoordinate2D(latitude: zone.latitude, longitude: zone.longitude),
                radius: min(zone.radiusM, manager.maximumRegionMonitoringDistance), identifier: zone.id)
            region.notifyOnEntry = true
            region.notifyOnExit = true
            return region
        }

        private static func matches(_ circle: CLCircularRegion, _ zone: LocationZone, in manager: CLLocationManager) -> Bool {
            abs(circle.center.latitude - zone.latitude) < 0.000_01
                && abs(circle.center.longitude - zone.longitude) < 0.000_01
                && abs(circle.radius - min(zone.radiusM, manager.maximumRegionMonitoringDistance)) < 1
        }

        private func received(_ fix: LocationFix) async {
            guard outbox.add(fix) else { return }
            save()
            await flush()
        }

        private func visited(_ visit: LocationFix) async {
            outbox.visit(visit)
            save()
            if visit.departedAt != nil { resume() }
            await flush()
        }

        private func zone(_ id: String, inside: Bool, position: LocationFix?) async {
            guard let model else { return }
            outbox.zone(id, inside: inside, at: model.repository.now(), position: position)
            save()
            await flush()
        }

        nonisolated private static func fix(_ location: CLLocation, source: LocationSource) -> LocationFix {
            LocationFix(
                latitude: location.coordinate.latitude, longitude: location.coordinate.longitude,
                accuracyM: location.horizontalAccuracy >= 0 ? location.horizontalAccuracy : nil,
                recordedAt: location.timestamp, source: source)
        }

        /// iOS gives `distantPast` for an arrival it did not see, `distantFuture` until the departure.
        nonisolated static func visitFix(
            latitude: Double, longitude: Double, accuracy: Double, arrival: Date, departure: Date, now: Date
        ) -> LocationFix {
            let arrived = arrival == .distantPast ? nil : arrival
            let departed = departure == .distantFuture ? nil : departure
            return LocationFix(
                latitude: latitude, longitude: longitude, accuracyM: accuracy >= 0 ? accuracy : nil,
                recordedAt: departed ?? arrived ?? now, source: .visit, arrivedAt: arrived, departedAt: departed)
        }

        private static func authorization(of status: CLAuthorizationStatus) -> Authorization {
            switch status {
            case .notDetermined: .notAsked
            case .authorizedWhenInUse: .whenInUse
            case .authorizedAlways: .always
            default: .denied
            }
        }
    #endif
}

#if os(iOS)
    extension LocationService: CLLocationManagerDelegate {
        // The delegate is called off the main actor; only Sendable values cross into it.
        nonisolated func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
            let status = manager.authorizationStatus
            Task { @MainActor in
                self.authorization = Self.authorization(of: status)
                if status == .authorizedWhenInUse, self.model?.settings.device.shareLocation == true {
                    self.manager?.requestAlwaysAuthorization()
                }
                if status == .authorizedAlways || status == .authorizedWhenInUse { self.arm() }
            }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
            guard let location = locations.last else { return }
            let fix = Self.fix(location, source: .significant)
            Task { @MainActor in
                var sourced = fix
                sourced.source = self.source(of: fix)
                if sourced.source == .significant { self.resume() }
                // The hub's request sends this fix itself, with its id.
                if self.answerWaiters(with: sourced) { return }
                await self.received(sourced)
            }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, didVisit visit: CLVisit) {
            let fix = Self.visitFix(
                latitude: visit.coordinate.latitude, longitude: visit.coordinate.longitude,
                accuracy: visit.horizontalAccuracy, arrival: visit.arrivalDate, departure: visit.departureDate, now: .now)
            Task { @MainActor in await self.visited(fix) }
        }

        nonisolated func locationManagerDidPauseLocationUpdates(_ manager: CLLocationManager) {
            let here = manager.location
            Task { @MainActor in self.paused(at: here) }
        }

        nonisolated func locationManagerDidResumeLocationUpdates(_ manager: CLLocationManager) {
            Task { @MainActor in
                self.updating = true
                self.stopFence()
            }
        }

        /// Called for `requestState(for:)` and at each crossing, alongside the enter and exit
        /// callbacks: the outbox turns a change of state into a crossing, once. The fence is
        /// regular tracking's own, never a zone of the hub.
        nonisolated func locationManager(_ manager: CLLocationManager, didDetermineState state: CLRegionState, for region: CLRegion) {
            guard state != .unknown, region.identifier != Self.fenceID else { return }
            let zone = region.identifier
            let position = manager.location.map { Self.fix($0, source: .region) }
            Task { @MainActor in await self.zone(zone, inside: state == .inside, position: position) }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, didEnterRegion region: CLRegion) {
            guard region.identifier != Self.fenceID else { return }
            let zone = region.identifier
            let position = manager.location.map { Self.fix($0, source: .region) }
            Task { @MainActor in await self.zone(zone, inside: true, position: position) }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, didExitRegion region: CLRegion) {
            if region.identifier == Self.fenceID {
                Task { @MainActor in self.resume() }
                return
            }
            let zone = region.identifier
            let position = manager.location.map { Self.fix($0, source: .region) }
            Task { @MainActor in await self.zone(zone, inside: false, position: position) }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, monitoringDidFailFor region: CLRegion?, withError error: any Error) {
            let message = error.localizedDescription
            Task { @MainActor in self.lastSystemError = message }
        }

        nonisolated func locationManager(_ manager: CLLocationManager, didFailWithError error: any Error) {
            // kCLErrorLocationUnknown is transient: Core Location keeps trying by itself.
            if (error as? CLError)?.code == .locationUnknown { return }
            let message = error.localizedDescription
            Task { @MainActor in
                self.lastSystemError = message
                _ = self.answerWaiters(with: nil)
            }
        }
    }
#endif

/// Where the outbox and the last success are kept: the app's own defaults, or the throwaway
/// domain of mock mode and tests (`DeviceSettingsStorage`).
enum LocationOutboxStorage {
    static let outboxKey = "lineup.location-outbox"
    static let sentKey = "lineup.location-sent-at"

    static func load() -> LocationOutbox {
        guard let data = DeviceSettingsStorage.defaults.data(forKey: outboxKey) else { return LocationOutbox() }
        return (try? JSONDecoder().decode(LocationOutbox.self, from: data)) ?? LocationOutbox()
    }

    static func save(_ outbox: LocationOutbox) {
        guard let data = try? JSONEncoder().encode(outbox) else { return }
        DeviceSettingsStorage.defaults.set(data, forKey: outboxKey)
    }

    static func lastSentAt() -> Date? {
        DeviceSettingsStorage.defaults.object(forKey: sentKey) as? Date
    }

    static func setLastSentAt(_ date: Date?) {
        DeviceSettingsStorage.defaults.set(date, forKey: sentKey)
    }
}
