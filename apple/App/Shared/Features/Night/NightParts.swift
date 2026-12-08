import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// A failure on Portrait or Rêves: the hub's own refusals in French, else the shared rows.
struct NightErrorRow: View {
    let error: APIError
    let off: String
    let retry: @MainActor () -> Void

    var body: some View {
        if let text = NightCopy.message(error, off: off) {
            SettingsNotice(symbol: "exclamationmark.circle.fill", tone: .hub.statusPending, text: text)
        } else {
            SettingsErrorRow(error: error, retry: retry)
        }
    }
}

/// The line at the top of Portrait and Rêves that says what the screen is for.
struct NightIntro: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.hub.body)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .listRowBackground(Color.clear)
            .listRowInsets(EdgeInsets())
    }
}

/// A short line after a write the hub refused or that found the page changed.
struct NightNoticeRow: View {
    let text: String

    var body: some View {
        SettingsNotice(symbol: "info.circle.fill", tone: .hub.statusPending, text: text)
    }
}

/// "Garder" / "Écarter" (or "Retenir" / "Écarter"), the one chosen drawn filled. Both stay
/// tappable while the hub accepts another answer; `locked` once it does not.
struct NightAnswerButtons: View {
    let answer: NightAnswer?
    var keepTitle = NightCopy.string("night.dreams.keep")
    var dropTitle = NightCopy.string("night.dreams.drop")
    var locked = false
    let busy: Bool
    let choose: (NightAnswer) -> Void

    var body: some View {
        HStack(spacing: Spacing.s) {
            button(keepTitle, symbol: "checkmark", answer: .kept)
            button(dropTitle, symbol: "xmark", answer: .dropped)
        }
        .controlSize(.small)
        .disabled(busy || locked)
    }

    @ViewBuilder
    private func button(_ title: String, symbol: String, answer: NightAnswer) -> some View {
        let chosen = self.answer == answer
        if chosen {
            Button { choose(answer) } label: { Label(title, systemImage: symbol) }
                .buttonStyle(.borderedProminent)
                .accessibilityAddTraits(.isSelected)
        } else {
            Button { choose(answer) } label: { Label(title, systemImage: symbol) }
                .buttonStyle(.bordered)
        }
    }
}

/// One line to reword: a line of the portrait, a fact of the memory. "Annuler" leading,
/// "Enregistrer" trailing; the hub's refusal stays under the field.
struct NightLineEditor: View {
    let title: String
    let footer: String
    let save: (String) async -> String?
    @Environment(\.dismiss) private var dismiss
    @State private var text: String
    @State private var busy = false
    @State private var problem: String?

    static let limit = 300

    init(title: String, text: String, footer: String, save: @escaping (String) async -> String?) {
        self.title = title
        self.footer = footer
        self.save = save
        _text = State(initialValue: text)
    }

    private var trimmed: String { text.split(whereSeparator: \.isWhitespace).joined(separator: " ") }

    var body: some View {
        Form {
            Section {
                TextField(title, text: $text, axis: .vertical)
                    .lineLimit(2...6)
                    .onChange(of: text) { _, value in
                        // One line: Return ends it instead of breaking it.
                        let line = value.filter { !$0.isNewline }
                        let kept = String(line.prefix(Self.limit))
                        if kept != value { text = kept }
                    }
                if let problem {
                    Text(problem)
                        .font(.hub.footnote)
                        .foregroundStyle(Color.hub.statusAttentionText)
                }
            } footer: {
                SettingsFooter(footer)
            }
        }
        .settingsForm()
        .navigationTitle(title)
        #if os(iOS)
        .navigationBarTitleDisplayMode(.inline)
        #endif
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button(CommonCopy.cancel) { dismiss() }
            }
            ToolbarItem(placement: .confirmationAction) {
                Button(CommonCopy.save) {
                    busy = true
                    Task {
                        problem = await save(trimmed)
                        busy = false
                        if problem == nil { dismiss() }
                    }
                }
                .disabled(busy || trimmed.isEmpty)
            }
        }
    }
}

/// A reminder to write from the assistant's words, in the app's own reminder form.
struct NightReminderDraft: Identifiable, Hashable {
    let title: String
    let details: String

    var id: String { title + "\n" + details }
}

extension View {
    /// The app's reminder form, prefilled; the user saves it or not.
    func nightReminderSheet(_ draft: Binding<NightReminderDraft?>) -> some View {
        sheet(item: draft) { draft in
            NavigationStack {
                ReminderFormView(prefilledTitle: draft.title, details: draft.details, space: .perso)
            }
            #if os(macOS)
            .frame(minWidth: 460, minHeight: 560)
            #endif
        }
    }
}
