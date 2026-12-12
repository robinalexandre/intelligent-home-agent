import HubAPI
import HubCore
import HubDesign
import SwiftUI
import WebKit

/// The remote browser's page inside the app, opened from a one-time link of the hub's door. Its
/// toolbar's key fills the login field the page has in focus from the phone's passwords; the hub
/// is asked which field that is every second and a half while the screen shows, and no more once
/// it closes.
struct RemoteBrowserScreen: View {
    let url: URL
    /// The hub serves the fill sheet (`password_fill`).
    let fills: Bool

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var field: LoginField?
    @State private var fillUnavailable = false
    @State private var filling: FillRequestItem?

    static let pollInterval: Duration = .milliseconds(1500)

    var body: some View {
        NavigationStack {
            WebView(url: url)
                .ignoresSafeArea(edges: .bottom)
                .navigationTitle(BrowserCopy.string("browser.title"))
                #if os(iOS)
                    .navigationBarTitleDisplayMode(.inline)
                #endif
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(BrowserCopy.string("browser.close")) { dismiss() }
                    }
                    if fills && !fillUnavailable {
                        ToolbarItem(placement: .primaryAction) {
                            Button {
                                if let field, field.canFill { filling = FillRequestItem(field: field) }
                            } label: {
                                Label(BrowserCopy.string("browser.fill"), systemImage: "key.fill")
                            }
                            .disabled(field?.canFill != true)
                            .accessibilityIdentifier("browser.fill")
                        }
                    }
                }
        }
        #if os(macOS)
            .frame(minWidth: 720, idealWidth: 960, minHeight: 560, idealHeight: 720)
        #endif
        .task(id: filling == nil) {
            // Stops when the screen closes (the task is cancelled) and while the sheet is open.
            guard fills, filling == nil else { return }
            await poll()
        }
        .sheet(item: $filling) { item in
            PasswordFillSheet(field: item.field) { _ in field = nil }
        }
    }

    private func poll() async {
        while !Task.isCancelled && !fillUnavailable {
            do {
                field = try await model.repository.client.send(Routes.Browser.loginField())
            } catch {
                // An older hub, or the fill turned off: the key goes away for this screen.
                if case .notFound = error { fillUnavailable = true }
                field = nil
            }
            try? await Task.sleep(for: Self.pollInterval)
        }
    }
}

/// Under the remote browser's row in Réglages › Fonctionnalités: its page in the app, and the fill
/// sheet for a page open anywhere else (Safari on the Mac, another device).
struct BrowserRowActions: View {
    /// The hub serves the fill sheet (`password_fill` on and served).
    let fills: Bool

    @Environment(AppModel.self) private var model
    @State private var noDoor = false
    @State private var opening = false
    @State private var page: BrowserPage?
    @State private var filling: FillRequestItem?
    /// What the hub says of the exits; nil on a hub without them.
    @State private var exits: BrowserExits?
    @State private var editing = false

    struct BrowserPage: Identifiable {
        let url: URL
        let id = UUID()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            // The row's own identifier covers these buttons: tests find them by their label.
            VStack(alignment: .leading, spacing: Spacing.s) {
                if !noDoor {
                    Button(BrowserCopy.string("browser.open")) { Task { await open() } }
                        .disabled(opening)
                        .accessibilityIdentifier("browser.open")
                }
                if fills {
                    Button(BrowserCopy.string("browser.fill")) { Task { await startFill() } }
                        .accessibilityIdentifier("browser.fill.row")
                }
            }
            .font(.hub.footnote.weight(.semibold))
            .buttonStyle(.borderless)
            if fills {
                Text(BrowserCopy.string("browser.fill.footer")).font(.hub.footnote).foregroundStyle(.secondary)
            }
            // Only where the hub serves the exits: an older one answers 404 and shows nothing.
            if exits != nil {
                Button(BrowserCopy.string("exits.open")) { editing = true }
                    .font(.hub.footnote.weight(.semibold))
                    .buttonStyle(.borderless)
                    .accessibilityIdentifier("browser.exits")
                Text(BrowserCopy.string("exits.footer")).font(.hub.footnote).foregroundStyle(.secondary)
            }
        }
        .task { exits = try? await model.repository.client.send(Routes.Browser.exits()) }
        .sheet(isPresented: $editing) {
            if let exits { BrowserExitsSheet(loaded: exits) }
        }
        .sheet(item: $filling) { item in
            PasswordFillSheet(field: item.field) { _ in }
        }
        #if os(iOS)
            .fullScreenCover(item: $page) { page in
                RemoteBrowserScreen(url: page.url, fills: fills)
            }
        #else
            .sheet(item: $page) { page in
                RemoteBrowserScreen(url: page.url, fills: fills)
            }
        #endif
    }

    private func open() async {
        opening = true
        defer { opening = false }
        do {
            let door = try await model.repository.client.send(Routes.Browser.door())
            if let url = door.url {
                page = BrowserPage(url: url)
            } else {
                model.toasts.show(ToastItem(BrowserCopy.string("browser.open.failed"), symbol: "exclamationmark.triangle.fill"))
            }
        } catch {
            // A hub whose browser page has a login of its own has no door: nothing to open here.
            if case .notFound = error {
                noDoor = true
            } else {
                model.toasts.show(ToastItem(BrowserCopy.string("browser.open.failed"), symbol: "exclamationmark.triangle.fill"))
            }
        }
    }

    private func startFill() async {
        switch await PasswordFillStart.check(model) {
        case .sheet(let field): filling = FillRequestItem(field: field)
        case .message(let text): model.toasts.show(ToastItem(text, symbol: "key"))
        }
    }
}
