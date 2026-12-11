import HubCore
import HubDesign
import HubIntents
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers

/// The composer pinned under the thread (DESIGN §7.13): attachments, a growing field (the
/// keyboard's own dictation works in it), and the microphone: hold to talk, slide up to keep
/// talking hands-free, slide left to cancel, tap for a hands-free note. Return sends on a
/// hardware keyboard, Shift-Return makes a new line.
struct ChatComposer: View {
    let recorder: VoiceRecorder
    /// Files dropped on the chat, taken as soon as they arrive.
    @Binding var dropped: [URL]
    @Environment(ChatStore.self) private var store
    @Environment(HubCapabilities.self) private var capabilities
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var scenePhase
    @State private var draft = ""
    @State private var attachments: [ChatStore.Attachment] = []
    @State private var notice: String?
    @State private var showsLibrary = false
    @State private var libraryItems: [PhotosPickerItem] = []
    @State private var showsFiles = false
    @State private var showsCamera = false
    @State private var micDenied = false
    @State private var pressing = false
    @State private var pressStart = Date.distantPast
    @State private var drag: CGSize = .zero
    @State private var lockTrigger = 0
    @State private var sendTrigger = 0
    #if os(iOS)
        @State private var focused = false
    #else
        @FocusState private var focused: Bool
    #endif

    private var canSend: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !attachments.isEmpty
    }

    /// The hub understands voice messages (`voice.transcription` of `GET /chat`).
    private var offersVoice: Bool { store.voice?.transcription == true }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            if let notice {
                Label(notice, systemImage: "info.circle")
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .transition(.opacity)
                    .onTapGesture { self.notice = nil }
            }
            if let replying = store.replying {
                ReplyBar(message: replying) { withAnimation(HubMotion.spring) { store.cancelReply() } }
                    .transition(.opacity)
            }
            if !attachments.isEmpty, !recorder.isActive {
                AttachmentStrip(attachments: attachments, removable: true) { id in
                    withAnimation(HubMotion.spring) { attachments.removeAll { $0.id == id } }
                }
            }
            HStack(alignment: .bottom, spacing: Spacing.s) {
                if recorder.isActive {
                    RecordingStrip(recorder: recorder, slide: drag.width, onCancel: cancelRecording)
                } else {
                    attachMenu
                    field
                }
                trailingButton
            }
        }
        .padding(.horizontal, Spacing.m)
        .padding(.top, Spacing.s)
        .padding(.bottom, Spacing.s)
        .frame(maxWidth: HubSize.readingWidth + Spacing.xxxl)
        .frame(maxWidth: .infinity)
        .background(.bar)
        .animation(HubMotion.spring, value: recorder.phase)
        .animation(HubMotion.spring, value: attachments)
        .animation(HubMotion.spring, value: store.replying?.id)
        .onChange(of: store.replying?.id) { _, id in
            if id != nil { focused = true }
        }
        .sensoryFeedback(.impact(weight: .medium), trigger: recorder.phase == .recording)
        .sensoryFeedback(.impact(weight: .light), trigger: lockTrigger)
        .sensoryFeedback(.impact(weight: .light), trigger: sendTrigger)
        .photosPicker(
            isPresented: $showsLibrary, selection: $libraryItems,
            maxSelectionCount: max(1, ChatUpload.maxCount - attachments.count), matching: .images,
            preferredItemEncoding: .compatible)
        .onChange(of: libraryItems) { _, items in
            guard !items.isEmpty else { return }
            libraryItems = []
            Task { await addPhotos(items) }
        }
        .fileImporter(isPresented: $showsFiles, allowedContentTypes: [.item], allowsMultipleSelection: true) { result in
            if case .success(let urls) = result { addFiles(urls) }
        }
        .onChange(of: dropped) { _, urls in
            guard !urls.isEmpty else { return }
            dropped = []
            addFiles(urls)
        }
        #if os(iOS)
            .fullScreenCover(isPresented: $showsCamera) {
                CameraPicker { data in
                    showsCamera = false
                    Task { await addPhoto(data) }
                } onCancel: {
                    showsCamera = false
                }
                .ignoresSafeArea()
            }
        #endif
        .onAppear(perform: recordIfAsked)
        .onChange(of: scenePhase) { _, phase in if phase == .active { recordIfAsked() } }
        .onReceive(NotificationCenter.default.publisher(for: PendingLink.didPost)) { _ in
            Task { @MainActor in recordIfAsked() }
        }
        .alert(ChatCopy.string("chat.voice.record"), isPresented: $micDenied) {
            Button(ChatCopy.string("chat.voice.open_settings")) { openSettings() }
            Button(CommonCopy.cancel, role: .cancel) {}
        } message: {
            Text(ChatCopy.string("chat.voice.denied"))
        }
    }

    // MARK: Parts

    private var attachMenu: some View {
        Menu {
            Button(ChatCopy.string("chat.composer.attach.photo"), systemImage: "photo.on.rectangle") { showsLibrary = true }
            #if os(iOS)
                if CameraPicker.isAvailable {
                    Button(ChatCopy.string("chat.composer.attach.camera"), systemImage: "camera") { showsCamera = true }
                }
            #endif
            Button(ChatCopy.string("chat.composer.attach.file"), systemImage: "doc") { showsFiles = true }
        } label: {
            Image(systemName: "plus")
                .font(.body.weight(.semibold))
                .frame(width: 36, height: 36)
                .background(.fill.tertiary, in: Circle())
                .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                .contentShape(Rectangle())
        }
        .menuIndicator(.hidden)
        .buttonStyle(.plain)
        .accessibilityLabel(ChatCopy.string("chat.composer.attach"))
        .disabled(attachments.count >= ChatUpload.maxCount)
    }

    private var field: some View {
        input
            .padding(.horizontal, Spacing.m + 2)
            .padding(.vertical, Spacing.s + 2)
            .frame(minHeight: HubSize.touchTarget - 4)
            .background(.fill.quaternary, in: RoundedRectangle(cornerRadius: Radius.hero, style: .continuous))
            .onChange(of: draft) { _, text in
                if text.count > ChatMessageIn.textLimit { draft = String(text.prefix(ChatMessageIn.textLimit)) }
            }
    }

    private var placeholder: String { ChatCopy.text("chat.composer.placeholder \(capabilities.assistantName)") }

    #if os(iOS)
    private var input: some View {
        ComposerTextView(text: $draft, isFocused: $focused, label: placeholder, onSend: send, onPaste: addPasted)
            .background(alignment: .topLeading) {
                if draft.isEmpty {
                    Text(placeholder)
                        .foregroundStyle(.tertiary)
                        .lineLimit(1)
                        .accessibilityHidden(true)
                }
            }
    }
    #else
    private var input: some View {
        TextField(ChatCopy.string("chat.composer.send"), text: $draft, prompt: Text(placeholder), axis: .vertical)
            .labelsHidden()
            .textFieldStyle(.plain)
            .lineLimit(1...6)
            .focused($focused)
            .onKeyPress(keys: [.return]) { press in
                guard !press.modifiers.contains(.shift) else { return .ignored }
                send()
                return .handled
            }
            .background(PasteKeyReader(isComposing: focused, onPaste: addPasted).accessibilityHidden(true))
            .accessibilityLabel(placeholder)
            .accessibilityIdentifier("ChatComposer")
    }
    #endif

    @ViewBuilder private var trailingButton: some View {
        if recorder.phase == .locked || canSend || !offersVoice {
            Button {
                if recorder.phase == .locked { sendRecording() } else { send() }
            } label: {
                Image(systemName: "arrow.up")
                    .font(.body.weight(.bold))
                    .foregroundStyle(Color.hub.onTint)
                    .frame(width: 36, height: 36)
                    .background(Color.hub.tint, in: Circle())
                    .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(recorder.phase != .locked && !canSend)
            .opacity(recorder.phase != .locked && !canSend ? 0.4 : 1)
            .keyboardShortcut(.return, modifiers: .command)
            .accessibilityLabel(ChatCopy.string(recorder.phase == .locked ? "chat.voice.send" : "chat.composer.send"))
            .transition(.scale.combined(with: .opacity))
        } else {
            micButton
                .transition(.scale.combined(with: .opacity))
        }
    }

    private var micButton: some View {
        let active = recorder.phase == .recording
        return Image(systemName: "mic.fill")
            .font(.body.weight(.semibold))
            .foregroundStyle(active ? Color.white : Color.hub.tint)
            .frame(width: active ? 52 : 36, height: active ? 52 : 36)
            .background(active ? Color.hub.statusAttention : Color.hub.tint.opacity(0.14), in: Circle())
            .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
            .contentShape(Rectangle())
            .overlay(alignment: .top) {
                if active {
                    LockHint(progress: min(1, max(0, -drag.height / 70)))
                        .offset(y: -86)
                        .transition(.move(edge: .bottom).combined(with: .opacity))
                }
            }
            #if os(iOS)
                .gesture(holdToTalk)
            #else
                .onTapGesture { beginRecording(locked: true) }
            #endif
            .accessibilityElement()
            .accessibilityLabel(ChatCopy.string("chat.voice.record"))
            .accessibilityHint(ChatCopy.string("chat.voice.hint"))
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { beginRecording(locked: true) }
            .help(ChatCopy.string("chat.voice.hint"))
    }

    private var holdToTalk: some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { value in
                if !pressing {
                    pressing = true
                    pressStart = .now
                    drag = .zero
                    beginRecording(locked: false)
                }
                guard recorder.phase == .recording else { return }
                drag = value.translation
                if value.translation.height < -70 {
                    recorder.lock()
                    lockTrigger += 1
                    drag = .zero
                } else if value.translation.width < -110 {
                    cancelRecording()
                }
            }
            .onEnded { _ in
                pressing = false
                drag = .zero
                guard recorder.phase == .recording else { return }
                // A tap starts a hands-free note; a hold sends on release.
                if Date.now.timeIntervalSince(pressStart) < 0.35 {
                    recorder.lock()
                    lockTrigger += 1
                } else {
                    sendRecording()
                }
            }
    }

    // MARK: Actions

    private func send() {
        guard canSend else { return }
        let text = draft
        let files = attachments
        draft = ""
        attachments = []
        notice = nil
        sendTrigger += 1
        Task { await store.send(text: text, attachments: files) }
    }

    /// "Parler à l’assistant" (a control, the Action button) opened the chat: a hands-free
    /// voice message starts at once.
    private func recordIfAsked() {
        guard offersVoice, !recorder.isActive, VoiceRequest.take() else { return }
        beginRecording(locked: true)
    }

    private func beginRecording(locked: Bool) {
        guard offersVoice, !recorder.isActive else { return }
        focused = false
        notice = nil
        switch VoiceRecorder.permission {
        case .granted:
            startRecorder(locked: locked)
        case .denied:
            pressing = false
            micDenied = true
        case .undetermined:
            Task {
                // The first press only asks: the next one records.
                _ = await VoiceRecorder.requestPermission()
                pressing = false
            }
        }
    }

    private func startRecorder(locked: Bool) {
        recorder.maxSeconds = TimeInterval(min(store.voice?.maxSeconds ?? 300, 300))
        recorder.onLimit = { sendRecording() }
        guard recorder.start() else {
            pressing = false
            notice = ChatCopy.string("chat.voice.failed")
            return
        }
        if locked { recorder.lock() }
    }

    private func sendRecording() {
        guard recorder.isActive else { return }
        guard let note = recorder.finish() else {
            notice = ChatCopy.string("chat.voice.too_short")
            return
        }
        sendTrigger += 1
        Task { await store.send(text: "", attachments: [note]) }
    }

    private func cancelRecording() {
        recorder.cancel()
        pressing = false
        drag = .zero
    }

    private func openSettings() {
        #if os(iOS)
        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
        #else
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone") { openURL(url) }
        #endif
    }

    // MARK: Files

    private func addPhotos(_ items: [PhotosPickerItem]) async {
        for item in items {
            guard let data = try? await item.loadTransferable(type: Data.self) else { continue }
            await addPhoto(data)
        }
    }

    private func addPhoto(_ data: Data) async {
        guard let jpeg = await PhotoProcessing.mealJPEG(from: data) else { return }
        add(ChatStore.Attachment(name: "photo-\(attachments.count + 1).jpg", mimetype: "image/jpeg", data: jpeg))
    }

    private func addFiles(_ urls: [URL]) {
        for url in urls {
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            guard let data = try? Data(contentsOf: url) else { continue }
            let type = UTType(filenameExtension: url.pathExtension)
            let mime = type?.preferredMIMEType ?? "application/octet-stream"
            add(ChatStore.Attachment(name: url.lastPathComponent, mimetype: mime, data: data))
        }
    }

    #if os(iOS)
    private func addPasted(_ providers: [NSItemProvider]) {
        for provider in providers {
            guard let type = provider.pastedFileType else { continue }
            let name = provider.suggestedName
            provider.loadPastedFile(type) { data in
                Task { await addPasted(data, type: type, name: name) }
            }
        }
    }
    #else
    private func addPasted() -> Bool {
        switch ClipboardFiles.read(.general) {
        case .urls(let urls):
            addFiles(urls)
        case .data(let data, let type):
            Task { await addPasted(data, type: type, name: nil) }
        case nil:
            return false
        }
        return true
    }
    #endif

    private func addPasted(_ data: Data, type: UTType, name: String?) async {
        if type.conforms(to: .image) {
            await addPhoto(data)
        } else {
            let mime = type.preferredMIMEType ?? "application/octet-stream"
            add(ChatStore.Attachment(name: PastedFile.name(name, type: type), mimetype: mime, data: data))
        }
    }

    private func add(_ attachment: ChatStore.Attachment) {
        let total = attachments.reduce(0) { $0 + $1.data.count } + attachment.data.count
        guard attachments.count < ChatUpload.maxCount, attachment.data.count <= ChatUpload.maxBytes,
            total <= ChatUpload.maxTotalBytes
        else {
            notice = ChatCopy.string("chat.composer.limit")
            return
        }
        attachments.append(attachment)
    }
}

/// The note being recorded: the time, the live waveform, and either "Glisse pour annuler" while
/// held or the bin once locked.
private struct RecordingStrip: View {
    let recorder: VoiceRecorder
    let slide: CGFloat
    let onCancel: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HStack(spacing: Spacing.m) {
            if recorder.phase == .locked {
                Button(action: onCancel) {
                    Image(systemName: "trash")
                        .foregroundStyle(Color.hub.statusAttention)
                        .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(ChatCopy.string("chat.voice.cancel"))
            } else {
                Circle()
                    .fill(Color.hub.statusAttention)
                    .frame(width: 10, height: 10)
                    .phaseAnimator([1.0, 0.35]) { dot, opacity in
                        dot.opacity(reduceMotion ? 1 : opacity)
                    } animation: { _ in .easeInOut(duration: 0.6) }
                    .frame(width: HubSize.touchTarget, height: HubSize.touchTarget)
                    .accessibilityHidden(true)
            }
            Text(ChatCopy.duration(recorder.elapsed))
                .font(.hub.meta)
                .monospacedDigit()
                .contentTransition(.numericText())
                .accessibilityLabel(ChatCopy.string("chat.voice.recording"))
                .accessibilityValue(ChatCopy.duration(recorder.elapsed))
            if recorder.phase == .locked {
                Waveform(levels: recorder.levels)
                    .frame(height: 26)
            } else {
                Spacer(minLength: 0)
                Label(ChatCopy.string("chat.voice.slide"), systemImage: "chevron.left")
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
                    .offset(x: min(0, slide))
                    .opacity(1 - min(0.7, Double(-min(0, slide)) / 160))
                Spacer(minLength: 0)
                Waveform(levels: recorder.levels)
                    .frame(width: 72, height: 22)
            }
        }
        .frame(maxWidth: .infinity, minHeight: HubSize.touchTarget)
        .padding(.trailing, Spacing.s)
        .background(.fill.quaternary, in: RoundedRectangle(cornerRadius: Radius.hero, style: .continuous))
    }
}

/// Above the microphone while it is held: slide up to here to keep recording hands-free.
private struct LockHint: View {
    let progress: CGFloat

    var body: some View {
        VStack(spacing: Spacing.xs) {
            Image(systemName: progress >= 1 ? "lock.fill" : "lock.open")
                .contentTransition(.symbolEffect(.replace))
            Image(systemName: "chevron.up")
                .font(.caption2.weight(.bold))
                .foregroundStyle(.secondary)
        }
        .font(.body.weight(.semibold))
        .padding(.vertical, Spacing.s)
        .padding(.horizontal, Spacing.s + 2)
        .background(.regularMaterial, in: Capsule())
        .shadow(color: .black.opacity(0.12), radius: 16, y: 4)
        .offset(y: -progress * 16)
        .accessibilityHidden(true)
    }
}

/// Files picked and not sent yet: thumbnails, or the file's kind and name.
struct AttachmentStrip: View {
    let attachments: [ChatStore.Attachment]
    let removable: Bool
    var remove: (UUID) -> Void = { _ in }

    var body: some View {
        ScrollView(.horizontal) {
            HStack(spacing: Spacing.s) {
                ForEach(attachments) { attachment in
                    AttachmentTile(attachment: attachment)
                        .overlay(alignment: .topTrailing) {
                            if removable {
                                Button {
                                    remove(attachment.id)
                                } label: {
                                    Image(systemName: "xmark.circle.fill")
                                        .symbolRenderingMode(.palette)
                                        .foregroundStyle(.white, .black.opacity(0.6))
                                        .font(.title3)
                                        .frame(width: HubSize.touchTarget, height: HubSize.touchTarget, alignment: .topTrailing)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .offset(x: 8, y: -8)
                                .accessibilityLabel(ChatCopy.text("chat.composer.remove \(attachment.name)"))
                            }
                        }
                }
            }
            .padding(.top, removable ? Spacing.s : 0)
            .padding(.trailing, removable ? Spacing.s : 0)
        }
        .scrollIndicators(.hidden)
    }
}

private struct AttachmentTile: View {
    let attachment: ChatStore.Attachment
    @State private var image: CGImage?

    var body: some View {
        Group {
            if let image {
                Image(decorative: image, scale: 1)
                    .resizable()
                    .scaledToFill()
            } else {
                VStack(spacing: Spacing.xs) {
                    Image(systemName: attachment.isAudio ? "waveform" : FileGrid.symbol(for: attachment.mimetype))
                        .font(.title3)
                        .foregroundStyle(Color.hub.assistantText)
                    Text(attachment.name)
                        .font(.caption2)
                        .lineLimit(2)
                        .multilineTextAlignment(.center)
                        .foregroundStyle(.secondary)
                }
                .padding(Spacing.xs)
            }
        }
        .frame(width: 64, height: 64)
        .background(.fill.tertiary)
        .clipShape(RoundedRectangle(cornerRadius: Radius.thumbnail, style: .continuous))
        .accessibilityElement()
        .accessibilityLabel(attachment.name)
        .task(id: attachment.id) {
            guard attachment.isImage else { return }
            let data = attachment.data
            image = await Task.detached(priority: .userInitiated) { PhotoProcessing.thumbnail(data, maxPixelSize: 192) }.value
        }
    }
}
