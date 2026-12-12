import HubAPI
import HubCore
import HubDesign
import HubStore
import SwiftUI

/// "Droits accordés" (DESIGN §6.7): what the latest run from the app may do in its folder and
/// what runs by itself there, each with the file it comes from. A headless run applies the
/// folder's Claude Code settings with no trust prompt, so this page is where they are seen.
struct SessionRightsScreen: View {
    let sessionID: String

    @Environment(SessionsRemoteStore.self) private var remote
    private let ages = RelativeAge()

    private var state: Loadable<SessionRightsReport> { remote.rights(for: sessionID) }

    var body: some View {
        content
            .navigationTitle(SessionsRemoteCopy.string("sessions.remote.rights.title"))
            #if os(iOS)
            .navigationBarTitleDisplayMode(.inline)
            #endif
            .task { await remote.refreshRights(sessionID) }
            .refreshable { await remote.refreshRights(sessionID) }
    }

    @ViewBuilder
    private var content: some View {
        if let report = state.value {
            if let rights = report.rights {
                list(rights, report: report)
            } else {
                EmptyState(SessionsRemoteCopy.string("sessions.remote.rights.empty"), symbol: "checkmark.shield", placement: .center)
            }
        } else if let error = state.error {
            let failure = SessionsCopy.errorCase(error)
            EmptyState(
                ErrorCopy.message(for: failure), symbol: ErrorCopy.symbol(for: failure), placement: .center,
                actionTitle: ErrorCopy.isRetryable(failure) ? CommonCopy.retry : nil, actionSymbol: "arrow.clockwise"
            ) { Task { await remote.refreshRights(sessionID) } }
        } else {
            ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func list(_ rights: SessionRights, report: SessionRightsReport) -> some View {
        List {
            Section {
                if let mode = rights.permissionMode {
                    row(SessionsRemoteCopy.string("sessions.remote.rights.mode.run"), value: SessionsRemoteCopy.mode(mode))
                }
                if let mode = rights.defaultMode {
                    row(
                        SessionsRemoteCopy.string("sessions.remote.rights.mode.default"), value: SessionsRemoteCopy.mode(mode.value),
                        source: mode.source)
                }
            } header: {
                Text(SessionsRemoteCopy.string("sessions.remote.rights.mode"))
            } footer: {
                if let at = report.reportedAt {
                    Text(SessionsRemoteCopy.string("sessions.remote.rights.reported \(ages.ago(at, now: HubClock.now))"))
                }
            }

            ForEach([RightsRuleKind.allow, .ask, .deny, .unknown], id: \.self) { kind in
                let rules = rights.rules(kind)
                if kind != .unknown || !rules.isEmpty {
                    Section {
                        if rules.isEmpty {
                            Text(SessionsRemoteCopy.string("sessions.remote.rights.none")).foregroundStyle(.secondary)
                        }
                        ForEach(Self.keyed(rules, "rule-\(kind.rawValue)"), id: \.key) { _, rule in
                            ruleRow(rule)
                        }
                    } header: {
                        Label(SessionsRemoteCopy.named("sessions.remote.rights.\(kind == .unknown ? "other" : kind.rawValue)"), systemImage: symbol(kind))
                    }
                }
            }

            Section {
                if rights.hooks.isEmpty {
                    Text(SessionsRemoteCopy.string("sessions.remote.rights.hooks.none")).foregroundStyle(.secondary)
                }
                ForEach(Self.keyed(rights.hooks, "hook"), id: \.key) { _, hook in
                    hookRow(hook)
                }
            } header: {
                Text(SessionsRemoteCopy.string("sessions.remote.rights.hooks"))
            }

            if !rights.files.isEmpty {
                Section {
                    ForEach(Self.keyed(rights.files, "file"), id: \.key) { _, file in
                        HStack(spacing: Spacing.s) {
                            Image(systemName: file.found ? "doc.text" : "doc")
                                .foregroundStyle(file.found ? Color.primary : Color.secondary)
                                .accessibilityHidden(true)
                            Text(file.path)
                                .font(.hub.footnote.monospaced())
                                .foregroundStyle(file.found ? .primary : .secondary)
                                .textSelection(.enabled)
                            Spacer(minLength: Spacing.s)
                            if let source = SessionsRemoteCopy.source(file.source) { sourceCapsule(source) }
                            if !file.found {
                                Text(SessionsRemoteCopy.string("sessions.remote.rights.file.missing"))
                                    .font(.hub.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                } header: {
                    Text(SessionsRemoteCopy.string("sessions.remote.rights.files"))
                } footer: {
                    VStack(alignment: .leading, spacing: Spacing.xs) {
                        if rights.truncated { Text(SessionsRemoteCopy.string("sessions.remote.rights.truncated")) }
                        Text(SessionsRemoteCopy.string("sessions.remote.rights.footer"))
                    }
                }
            }
        }
        #if os(iOS)
        .listStyle(.insetGrouped)
        #endif
    }

    /// Rows keyed by their section and place: one `List` holds them all, so an offset alone
    /// would be the same id in two sections and draw one row in the other's place.
    private static func keyed<T>(_ items: [T], _ section: String) -> [(key: String, item: T)] {
        items.enumerated().map { ("\(section)-\($0.offset)", $0.element) }
    }

    private func symbol(_ kind: RightsRuleKind) -> String {
        switch kind {
        case .allow: "checkmark.circle"
        case .ask: "questionmark.circle"
        case .deny: "xmark.octagon"
        case .unknown: "circle.dashed"
        }
    }

    private func row(_ title: String, value: String, source: String? = nil) -> some View {
        HStack(spacing: Spacing.s) {
            Text(title)
            Spacer(minLength: Spacing.s)
            Text(value).foregroundStyle(.secondary)
            if let source = SessionsRemoteCopy.source(source) { sourceCapsule(source) }
        }
    }

    private func ruleRow(_ rule: RightsRule) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Spacing.s) {
            Text(SessionsCopy.redacted(rule.rule))
                .font(.hub.footnote.monospaced())
                .textSelection(.enabled)
            Spacer(minLength: Spacing.s)
            if let source = SessionsRemoteCopy.source(rule.source) { sourceCapsule(source) }
        }
    }

    private func hookRow(_ hook: RightsHook) -> some View {
        VStack(alignment: .leading, spacing: Spacing.xs) {
            HStack(spacing: Spacing.s) {
                Text(hook.event).font(.hub.rowTitle.weight(.semibold))
                Text(hook.matcher.flatMap { $0.isEmpty ? nil : $0 } ?? SessionsRemoteCopy.string("sessions.remote.rights.matcher.all"))
                    .font(.hub.footnote.monospaced())
                    .foregroundStyle(.secondary)
                Spacer(minLength: Spacing.s)
                if let source = SessionsRemoteCopy.source(hook.source) { sourceCapsule(source) }
            }
            if let command = hook.command, !command.isEmpty {
                Text(SessionsCopy.redacted(command))
                    .font(.hub.footnote.monospaced())
                    .textSelection(.enabled)
            }
        }
        .padding(.vertical, Spacing.xxs)
    }

    private func sourceCapsule(_ source: String) -> some View {
        Text(source)
            .font(.hub.chip)
            .foregroundStyle(.secondary)
            .padding(.horizontal, Spacing.s)
            .padding(.vertical, Spacing.xxs)
            .background(Color.secondary.opacity(0.14), in: .capsule)
    }
}
