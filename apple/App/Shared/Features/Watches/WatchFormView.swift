import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// Makes a watch, or changes one: what to look for, where, how often, and what to be told. The hub
/// checks every value again and says which one it refuses.
struct WatchFormView: View {
    let watch: WatchDetail?
    let sites: [WatchCatalogSite]
    let saved: (WatchDetail) -> Void
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    @State private var query = ""
    @State private var name = ""
    @State private var kind: WatchKind = .object
    @State private var maxPrice = ""
    @State private var currency = ""
    @State private var place = ""
    @State private var radius = ""
    @State private var usesDates = false
    @State private var dateFrom = HubClock.now
    @State private var dateTo = HubClock.now.addingTimeInterval(7 * 86_400)
    @State private var condition: WatchCondition = .any
    @State private var chosen: [String] = ["any"]
    @State private var newSite = ""
    @State private var every = "day"
    @State private var at = Self.time(from: "09:00")
    @State private var alertNew = true
    @State private var drop = ""
    @State private var below = ""
    @State private var backInStock = false
    @State private var error: APIError?
    @State private var saving = false
    /// One key per form, kept across a retry so the hub makes the watch once.
    @State private var key = UUID().uuidString.lowercased()

    init(watch: WatchDetail?, sites: [WatchCatalogSite], saved: @escaping (WatchDetail) -> Void) {
        self.watch = watch
        self.sites = sites
        self.saved = saved
        guard let watch else {
            _currency = State(initialValue: Locale.hub.currency?.identifier ?? "")
            return
        }
        let criteria = watch.criteria
        _query = State(initialValue: watch.summary.query)
        _name = State(initialValue: watch.summary.name == watch.summary.query ? "" : watch.summary.name)
        _kind = State(initialValue: watch.summary.kind == .unknown ? .other : watch.summary.kind)
        _maxPrice = State(initialValue: criteria.maxPrice.map(Self.number) ?? "")
        _currency = State(initialValue: criteria.currency)
        _place = State(initialValue: criteria.place)
        _radius = State(initialValue: criteria.radiusKm.map(String.init) ?? "")
        _usesDates = State(initialValue: !criteria.dateFrom.isEmpty)
        if let from = LocalDay(criteria.dateFrom)?.noon(in: .current) { _dateFrom = State(initialValue: from) }
        if let to = LocalDay(criteria.dateTo)?.noon(in: .current) { _dateTo = State(initialValue: to) }
        _condition = State(initialValue: criteria.condition)
        _chosen = State(initialValue: watch.sites.map(\.source))
        _every = State(initialValue: watch.summary.every)
        _at = State(initialValue: Self.time(from: watch.summary.at))
        _alertNew = State(initialValue: watch.alerts.new)
        _drop = State(initialValue: watch.alerts.dropPercent.map(Self.number) ?? "")
        _below = State(initialValue: watch.alerts.below.map(Self.number) ?? "")
        _backInStock = State(initialValue: watch.alerts.backInStock)
    }

    var body: some View {
        Form {
            if let error {
                Section {
                    SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: message(error))
                }
            }
            Section {
                TextField(WatchesCopy.string("watches.form.query"), text: $query, axis: .vertical)
                TextField(WatchesCopy.string("watches.form.name"), text: $name)
                Picker(WatchesCopy.string("watches.form.kind"), selection: $kind) {
                    ForEach(WatchKind.offered, id: \.self) { Text(WatchesCopy.kind($0)).tag($0) }
                }
            } footer: {
                SettingsFooter(WatchesCopy.string("watches.form.query.footer"))
            }
            Section(WatchesCopy.string("watches.form.criteria")) {
                HStack {
                    TextField(WatchesCopy.string("watches.form.max_price"), text: $maxPrice)
                        #if os(iOS)
                        .keyboardType(.decimalPad)
                        #endif
                    TextField(WatchesCopy.string("watches.form.currency"), text: $currency)
                        .frame(maxWidth: 70)
                        #if os(iOS)
                        .textInputAutocapitalization(.characters)
                        #endif
                }
                TextField(WatchesCopy.string("watches.form.place"), text: $place)
                if !place.isEmpty {
                    TextField(WatchesCopy.string("watches.form.radius"), text: $radius)
                        #if os(iOS)
                        .keyboardType(.numberPad)
                        #endif
                }
                Picker(WatchesCopy.string("watches.form.condition"), selection: $condition) {
                    ForEach(WatchCondition.offered, id: \.self) { Text(WatchesCopy.condition($0)).tag($0) }
                }
                Toggle(WatchesCopy.string("watches.form.dates"), isOn: $usesDates)
                if usesDates {
                    DatePicker(WatchesCopy.string("watches.form.from"), selection: $dateFrom, displayedComponents: .date)
                    DatePicker(WatchesCopy.string("watches.form.to"), selection: $dateTo, in: dateFrom..., displayedComponents: .date)
                }
            }
            sitesSection
            Section(WatchesCopy.string("watches.form.every")) {
                Picker(WatchesCopy.string("watches.form.every"), selection: $every) {
                    ForEach(WatchEvery.offered, id: \.self) { Text(WatchesCopy.everyChoice($0)).tag($0) }
                }
                if WatchEvery.daily.contains(every) {
                    DatePicker(WatchesCopy.string("watches.form.at"), selection: $at, displayedComponents: .hourAndMinute)
                }
            }
            Section {
                Toggle(WatchesCopy.string("watches.alert.new"), isOn: $alertNew)
                LabeledContent(WatchesCopy.string("watches.form.drop")) {
                    TextField("5", text: $drop).multilineTextAlignment(.trailing).frame(maxWidth: 90)
                }
                LabeledContent(WatchesCopy.string("watches.form.below")) {
                    TextField(WatchesCopy.string("watches.form.price"), text: $below).multilineTextAlignment(.trailing).frame(maxWidth: 110)
                }
                Toggle(WatchesCopy.string("watches.alert.stock"), isOn: $backInStock)
            } header: {
                Text(WatchesCopy.string("watches.detail.alerts"))
            } footer: {
                SettingsFooter(WatchesCopy.string("watches.detail.safety"))
            }
        }
        .settingsForm()
        .navigationTitle(WatchesCopy.string(watch == nil ? "watches.form.title.new" : "watches.form.title.edit"))
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button(CommonCopy.cancel) { dismiss() }
            }
            ToolbarItem(placement: .confirmationAction) {
                Button(CommonCopy.save) { Task { await save() } }
                    .disabled(saving || query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || chosen.isEmpty)
            }
        }
    }

    private var sitesSection: some View {
        Section {
            ForEach(chosen, id: \.self) { source in
                HStack {
                    Text(label(of: source))
                    Spacer()
                    if let site = sites.first(where: { $0.key == source }), site.status != .ready {
                        Text(WatchesCopy.siteStatus(site.status)).font(.footnote).foregroundStyle(Color.hub.statusPendingText)
                    }
                    Button(CommonCopy.delete, systemImage: "minus.circle") { chosen.removeAll { $0 == source } }
                        .labelStyle(.iconOnly)
                        .buttonStyle(.borderless)
                        .foregroundStyle(.secondary)
                }
            }
            Menu(WatchesCopy.string("watches.form.sites.add")) {
                ForEach(offered) { site in
                    Button(site.key == "any" ? WatchesCopy.string("watches.site.any") : site.label) { chosen.append(site.key) }
                }
            }
            .disabled(chosen.count >= 8)
            HStack {
                TextField(WatchesCopy.string("watches.form.sites.address"), text: $newSite)
                    #if os(iOS)
                    .textInputAutocapitalization(.never)
                    .keyboardType(.URL)
                    #endif
                    .autocorrectionDisabled()
                    .onSubmit(addAddress)
                Button(WatchesCopy.string("watches.form.sites.add.one"), systemImage: "plus.circle", action: addAddress)
                    .labelStyle(.iconOnly)
                    .buttonStyle(.borderless)
                    .disabled(newSite.trimmingCharacters(in: .whitespaces).isEmpty || chosen.count >= 8)
            }
        } header: {
            Text(WatchesCopy.string("watches.detail.sites"))
        } footer: {
            SettingsFooter(WatchesCopy.string("watches.form.sites.footer"))
        }
    }

    /// The sites known by name for this kind (any site first), not chosen yet.
    private var offered: [WatchCatalogSite] {
        let known = sites.isEmpty ? [WatchCatalogSite(key: "any")] : sites
        return known.filter { !chosen.contains($0.key) && ($0.kinds.isEmpty || $0.kinds.contains(kind) || kind == .other) }
    }

    private func label(of source: String) -> String {
        if source == "any" { return WatchesCopy.string("watches.site.any") }
        return sites.first { $0.key == source }?.label ?? source
    }

    private func addAddress() {
        let address = newSite.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !address.isEmpty, !chosen.contains(address), chosen.count < 8 else { return }
        chosen.append(address)
        newSite = ""
    }

    // MARK: Saving

    private var input: WatchInput {
        let criteria = WatchCriteria(
            maxPrice: Self.parse(maxPrice), currency: currency.trimmingCharacters(in: .whitespaces).uppercased(),
            place: place.trimmingCharacters(in: .whitespaces), radiusKm: place.isEmpty ? nil : Self.parse(radius).map { Int($0) },
            dateFrom: usesDates ? LocalDay(dateFrom, in: .current).description : "", dateTo: usesDates ? LocalDay(dateTo, in: .current).description : "",
            condition: condition)
        let alerts = WatchAlerts(new: alertNew, dropPercent: Self.parse(drop), below: Self.parse(below), backInStock: backInStock)
        let time = at.formatted(.dateTime.hour(.twoDigits(amPM: .omitted)).minute(.twoDigits).locale(Locale(identifier: "en_GB")))
        return WatchInput(
            query: query.trimmingCharacters(in: .whitespacesAndNewlines), name: name.trimmingCharacters(in: .whitespaces),
            kind: kind, criteria: criteria, sites: chosen, every: every, at: time, alerts: alerts)
    }

    private func save() async {
        saving = true
        defer { saving = false }
        do throws(APIError) {
            let client = model.repository.client
            let result: WatchDetail =
                if let watch {
                    try await client.send(Routes.Watches.update(watch.id, input)).watch
                } else {
                    try await client.send(Routes.Watches.create(input, idempotencyKey: key)).watch
                }
            saved(result)
            dismiss()
        } catch {
            withAnimation { self.error = error }
        }
    }

    private func message(_ error: APIError) -> String {
        switch error {
        case .invalid(_, let detail): WatchesCopy.string("watches.form.invalid \(detail)")
        case .server(409, "too_many"?, _): WatchesCopy.string("watches.form.too_many")
        default: ErrorCopy.message(for: error.errorCase)
        }
    }

    private static func parse(_ text: String) -> Double? {
        let cleaned = text.replacingOccurrences(of: ",", with: ".").filter { $0.isNumber || $0 == "." }
        return cleaned.isEmpty ? nil : Double(cleaned)
    }

    private static func number(_ value: Double) -> String {
        value == value.rounded() ? String(Int(value)) : String(value)
    }

    private static func time(from text: String) -> Date {
        let parts = text.split(separator: ":").compactMap { Int($0) }
        var components = Calendar.current.dateComponents([.year, .month, .day], from: HubClock.now)
        components.hour = parts.first ?? 9
        components.minute = parts.count > 1 ? parts[1] : 0
        return Calendar.current.date(from: components) ?? HubClock.now
    }
}
