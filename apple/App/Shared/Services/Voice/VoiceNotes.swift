import AVFoundation
import Foundation
import Observation
#if os(iOS)
import UIKit
#endif

/// Records a voice message for the chat (DESIGN §7.13): AAC in an MP4 file, mono, small enough
/// for the hub's 10 MiB, with the level sampled for the live waveform. On iOS the audio session
/// is taken for the recording and handed back after.
@Observable @MainActor
final class VoiceRecorder {
    enum Phase: Equatable {
        case idle
        case recording
        /// Held hands-free after sliding up: stop and send, or cancel, with the buttons.
        case locked
    }

    enum Permission: Equatable {
        case granted
        case denied
        case undetermined
    }

    private(set) var phase: Phase = .idle
    /// The last levels, 0…1, newest last: the live waveform.
    private(set) var levels: [Float] = []
    private(set) var elapsed: TimeInterval = 0
    /// How long a note may run (`voice.max_seconds` of `GET /chat`).
    var maxSeconds: TimeInterval = 300

    static let liveSamples = 48
    static let minimumSeconds: TimeInterval = 0.8

    @ObservationIgnored private var recorder: AVAudioRecorder?
    @ObservationIgnored private var meter: Task<Void, Never>?
    @ObservationIgnored private var url: URL?
    /// Called when the note reaches `maxSeconds`: the caller sends what was recorded.
    @ObservationIgnored var onLimit: (@MainActor () -> Void)?

    var isActive: Bool { phase != .idle }

    static var permission: Permission {
        #if os(iOS)
        switch AVAudioApplication.shared.recordPermission {
        case .granted: .granted
        case .denied: .denied
        default: .undetermined
        }
        #else
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: .granted
        case .denied, .restricted: .denied
        default: .undetermined
        }
        #endif
    }

    /// Asks the first time; `false` once the person said no.
    static func requestPermission() async -> Bool {
        #if os(iOS)
        await AVAudioApplication.requestRecordPermission()
        #else
        await AVCaptureDevice.requestAccess(for: .audio)
        #endif
    }

    /// Starts a note; `false` when the microphone could not be opened.
    func start() -> Bool {
        guard phase == .idle else { return true }
        #if os(iOS)
        let session = AVAudioSession.sharedInstance()
        do {
            try session.setCategory(.playAndRecord, mode: .spokenAudio, options: [.defaultToSpeaker, .allowBluetoothHFP])
            try session.setActive(true)
        } catch {
            return false
        }
        #endif
        let file = FileManager.default.temporaryDirectory.appending(path: "lineup-voice-\(UUID().uuidString).m4a")
        let settings: [String: Any] = [
            AVFormatIDKey: kAudioFormatMPEG4AAC,
            AVSampleRateKey: 24_000,
            AVNumberOfChannelsKey: 1,
            AVEncoderBitRateKey: 32_000,
            AVEncoderAudioQualityKey: AVAudioQuality.medium.rawValue,
        ]
        guard let made = try? AVAudioRecorder(url: file, settings: settings) else {
            releaseSession()
            return false
        }
        made.isMeteringEnabled = true
        guard made.record(forDuration: maxSeconds) else {
            releaseSession()
            return false
        }
        recorder = made
        url = file
        levels = []
        elapsed = 0
        phase = .recording
        meter = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(60))
                self?.sample()
            }
        }
        return true
    }

    func lock() {
        guard phase == .recording else { return }
        phase = .locked
    }

    /// Stops and hands the note, or `nil` when it was too short to say anything.
    func finish() -> ChatStore.Attachment? {
        guard let recorder, let url else { return nil }
        let seconds = recorder.isRecording ? recorder.currentTime : elapsed
        recorder.stop()
        reset()
        defer { try? FileManager.default.removeItem(at: url) }
        guard seconds >= Self.minimumSeconds, let data = try? Data(contentsOf: url), !data.isEmpty else { return nil }
        return ChatStore.Attachment(name: "message-vocal.m4a", mimetype: "audio/mp4", data: data)
    }

    func cancel() {
        recorder?.stop()
        recorder?.deleteRecording()
        reset()
    }

    private func reset() {
        meter?.cancel()
        meter = nil
        recorder = nil
        url = nil
        phase = .idle
        releaseSession()
    }

    private func releaseSession() {
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: [.notifyOthersOnDeactivation])
        #endif
    }

    private func sample() {
        guard let recorder, phase != .idle else { return }
        // `record(forDuration:)` stopped it at the limit.
        guard recorder.isRecording else {
            onLimit?()
            return
        }
        recorder.updateMeters()
        // -50 dB and below is silence; 0 dB the loudest.
        let power = recorder.averagePower(forChannel: 0)
        let level = max(0, min(1, (power + 50) / 50))
        levels.append(level)
        if levels.count > Self.liveSamples { levels.removeFirst(levels.count - Self.liveSamples) }
        elapsed = recorder.currentTime
    }
}

/// Plays one voice note at a time: the user's or the assistant's, with its position for the
/// scrubber. The hub's spoken replies are MP3: `AVAudioPlayer` drops the end of Ogg/Opus.
@Observable @MainActor
final class VoicePlayer: NSObject, AVAudioPlayerDelegate {
    private(set) var current: String?
    private(set) var isPlaying = false
    private(set) var position: TimeInterval = 0
    private(set) var durations: [String: TimeInterval] = [:]
    private(set) var failed: Set<String> = []

    @ObservationIgnored private var player: AVAudioPlayer?
    @ObservationIgnored private var ticker: Task<Void, Never>?

    func duration(of id: String) -> TimeInterval? { durations[id] }

    func toggle(_ id: String, data: Data) {
        if current == id, let player {
            if player.isPlaying { pause() } else { resume() }
            return
        }
        stop()
        do {
            #if os(iOS)
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .spokenAudio)
            try AVAudioSession.sharedInstance().setActive(true)
            #endif
            let made = try AVAudioPlayer(data: data)
            made.delegate = self
            durations[id] = made.duration
            player = made
            current = id
            position = 0
            resume()
        } catch {
            failed.insert(id)
        }
    }

    func seek(_ id: String, to time: TimeInterval) {
        guard current == id, let player else { return }
        player.currentTime = max(0, min(time, player.duration))
        position = player.currentTime
    }

    func pause() {
        player?.pause()
        isPlaying = false
        ticker?.cancel()
    }

    func stop() {
        player?.stop()
        player = nil
        current = nil
        isPlaying = false
        position = 0
        ticker?.cancel()
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: [.notifyOthersOnDeactivation])
        #endif
    }

    private func resume() {
        guard let player, player.play() else { return }
        isPlaying = true
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(100))
                guard let self, let player = self.player else { return }
                self.position = player.currentTime
            }
        }
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor in self.stop() }
    }
}
