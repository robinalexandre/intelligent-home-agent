import HubAPI
import HubCore
import HubDesign
import SwiftUI

/// What a session waits on, answered from the app (DESIGN §6.7): a permission prompt (Allow /
/// Deny), a plan to approve, or questions with choices to tap, one or several. Nothing runs
/// without the user's allow; no answer within the hub's delay is a deny on the computer.
struct RemotePromptCard: View {
    let prompt: RemotePrompt

    @Environment(SessionsRemoteStore.self) private var remote
    @State private var choices: [String: Set<String>] = [:]
    @State private var ownWords: [String: String] = [:]
    @State private var asksReason = false
    @State private var reason = ""
    @State private var isSending = false
    @State private var problem: String?

    private let ages = RelativeAge()

    var body: some View {
        VStack(alignment: .leading, spacing: Spacing.m) {
            header
            if let summary = prompt.summary, !summary.isEmpty {
                Text(SessionsCopy.redacted(summary))
                    .font(.hub.rowTitle)
                    .textSelection(.enabled)
            }
            if let detail = prompt.detail, !detail.isEmpty {
                detailView(detail)
            }
            if prompt.isQuestion {
                ForEach(prompt.questions ?? []) { question in
                    questionView(question)
                }
            }
            if let problem {
                Text(SessionsRemoteCopy.markdown(problem))
                    .font(.hub.footnote)
                    .foregroundStyle(Color.hub.statusAttentionText)
            }
            buttons
            if let expires = prompt.expiresAt {
                Text(SessionsRemoteCopy.string("sessions.remote.prompt.expires \(ages.clock(expires))"))
                    .font(.hub.meta)
                    .foregroundStyle(.secondary)
            }
        }
        .hubCard()
        .overlay(
            RoundedRectangle(cornerRadius: Radius.card, style: .continuous)
                .strokeBorder(Color.hub.statusPending.opacity(0.6), lineWidth: 1))
        .accessibilityElement(children: .contain)
        .alert(SessionsRemoteCopy.string("sessions.remote.prompt.deny"), isPresented: $asksReason) {
            TextField(SessionsRemoteCopy.string("sessions.remote.prompt.deny.reason"), text: $reason)
            Button(SessionsRemoteCopy.string("sessions.remote.prompt.deny"), role: .destructive) {
                send(.deny, message: reason)
            }
            Button(CommonCopy.cancel, role: .cancel) {}
        }
    }

    private var header: some View {
        HStack(spacing: Spacing.s) {
            Image(systemName: symbol)
                .foregroundStyle(Color.hub.statusPending)
                .accessibilityHidden(true)
            Text(SessionsRemoteCopy.promptTitle(prompt))
                .font(.hub.kicker)
            if let tool = prompt.tool, !tool.isEmpty, prompt.kind == .permission {
                Text(tool)
                    .font(.hub.chip.monospaced())
                    .padding(.horizontal, Spacing.s)
                    .padding(.vertical, Spacing.xxs)
                    .background(Color.secondary.opacity(0.14), in: .capsule)
            }
            Spacer(minLength: 0)
        }
    }

    private var symbol: String {
        switch prompt.kind {
        case .question: "questionmark.bubble"
        case .plan: "list.bullet.clipboard"
        case .permission, .unknown: "hand.raised"
        }
    }

    /// A command or an edit scrolls sideways, a plan wraps; both stop at a few lines so the
    /// buttons stay in view.
    @ViewBuilder
    private func detailView(_ detail: String) -> some View {
        let text = Text(SessionsCopy.redacted(detail))
            .font(.hub.footnote.monospaced())
            .textSelection(.enabled)
            .padding(Spacing.s)
        Group {
            if prompt.kind == .plan {
                text.lineLimit(16)
                    .frame(maxWidth: .infinity, alignment: .leading)
            } else {
                ScrollView(.horizontal) {
                    text.lineLimit(10).fixedSize(horizontal: true, vertical: false)
                }
                .fixedSize(horizontal: false, vertical: true)
            }
        }
        .background(Color.secondary.opacity(0.1), in: .rect(cornerRadius: Radius.thumbnail))
    }

    private func questionView(_ question: RemoteQuestion) -> some View {
        VStack(alignment: .leading, spacing: Spacing.s) {
            if let header = question.header, !header.isEmpty {
                Text(header.uppercased())
                    .font(.hub.sectionHeader)
                    .foregroundStyle(.secondary)
            }
            Text(SessionsCopy.redacted(question.question))
                .font(.hub.rowTitle.weight(.semibold))
            if question.multiSelect {
                Text(SessionsRemoteCopy.string("sessions.remote.prompt.multi"))
                    .font(.hub.footnote)
                    .foregroundStyle(.secondary)
            }
            ForEach(question.options) { option in
                optionButton(option, of: question)
            }
            TextField(
                SessionsRemoteCopy.string("sessions.remote.prompt.other"),
                text: Binding(get: { ownWords[question.question] ?? "" }, set: { ownWords[question.question] = $0 }),
                axis: .vertical
            )
            .textFieldStyle(.roundedBorder)
            .lineLimit(1...4)
        }
    }

    private func optionButton(_ option: RemoteQuestionOption, of question: RemoteQuestion) -> some View {
        let isOn = choices[question.question, default: []].contains(option.label)
        return Button {
            toggle(option.label, in: question)
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
                Image(systemName: question.multiSelect ? (isOn ? "checkmark.square.fill" : "square") : (isOn ? "largecircle.fill.circle" : "circle"))
                    .foregroundStyle(isOn ? Color.hub.tint : .secondary)
                VStack(alignment: .leading, spacing: Spacing.xxs) {
                    Text(option.label)
                        .font(.hub.rowTitle)
                        .foregroundStyle(.primary)
                    if let description = option.description, !description.isEmpty {
                        Text(description)
                            .font(.hub.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(.vertical, Spacing.xs)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isOn ? .isSelected : [])
    }

    @ViewBuilder
    private var buttons: some View {
        HStack(spacing: Spacing.m) {
            if prompt.isQuestion {
                Button {
                    send(.allow, answers: answers)
                } label: {
                    Text(SessionsRemoteCopy.string("sessions.remote.prompt.answer"))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .disabled(answers == nil || isSending)
            } else {
                Button {
                    send(.allow)
                } label: {
                    Text(SessionsRemoteCopy.string(prompt.kind == .plan ? "sessions.remote.prompt.approve_plan" : "sessions.remote.prompt.allow"))
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .disabled(isSending)
            }
            Button(role: .destructive) {
                reason = ""
                asksReason = true
            } label: {
                Text(SessionsRemoteCopy.string("sessions.remote.prompt.deny"))
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .disabled(isSending)
        }
        .controlSize(.large)
    }

    /// One answer per question once each has a choice or words; words win over a choice for a
    /// single-choice question, and join the choices of a multiple one.
    private var answers: [String: RemoteAnswerValue]? {
        var result: [String: RemoteAnswerValue] = [:]
        for question in prompt.questions ?? [] {
            let words = (ownWords[question.question] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let picked = question.options.map(\.label).filter { choices[question.question, default: []].contains($0) }
            if question.multiSelect {
                let all = picked + (words.isEmpty ? [] : [words])
                guard !all.isEmpty else { return nil }
                result[question.question] = .many(all)
            } else if !words.isEmpty {
                result[question.question] = .one(words)
            } else if let first = picked.first {
                result[question.question] = .one(first)
            } else {
                return nil
            }
        }
        return result
    }

    private func toggle(_ label: String, in question: RemoteQuestion) {
        var set = choices[question.question, default: []]
        if question.multiSelect {
            if set.contains(label) { set.remove(label) } else { set.insert(label) }
        } else {
            set = set.contains(label) ? [] : [label]
            ownWords[question.question] = ""
        }
        choices[question.question] = set
    }

    private func send(_ decision: RemoteDecision, message: String? = nil, answers: [String: RemoteAnswerValue]? = nil) {
        let trimmed = message?.trimmingCharacters(in: .whitespacesAndNewlines)
        isSending = true
        problem = nil
        Task {
            defer { isSending = false }
            do throws(APIError) {
                try await remote.answer(
                    prompt,
                    RemoteAnswer(decision: decision, message: trimmed?.isEmpty == false ? String(trimmed!.prefix(1000)) : nil, answers: answers))
            } catch {
                problem = SessionsRemoteCopy.message(for: error)
            }
        }
    }
}
