import SwiftUI

/// Sessions: list, search, transcript, outline, sub-agents (DESIGN §6.7).
struct SessionsRootView: View {
    let route: SessionsRoute

    var body: some View {
        switch route {
        case .list:
            SessionsScreen()
        case .search(let query):
            SessionsScreen(initialQuery: query)
        case .transcript(let id, let message):
            TranscriptScreen(target: .session(id, message: message))
        case .agent(let session, let agent):
            TranscriptScreen(target: TranscriptTarget(sessionID: session, stream: agent))
        case .outline(let id):
            TranscriptOutlineRoute(sessionID: id)
        case .newSession:
            NewSessionSheet()
        case .rights(let id):
            SessionRightsScreen(sessionID: id)
        }
    }
}

#Preview("Sessions") {
    NavigationStack { SessionsRootView(route: .list) }
        .previewEnvironment()
}

#Preview("Sessions, dark") {
    NavigationStack { SessionsRootView(route: .list) }
        .previewEnvironment()
        .preferredColorScheme(.dark)
}

#Preview("Transcript") {
    NavigationStack { SessionsRootView(route: .transcript(id: "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f", message: nil)) }
        .previewEnvironment()
}

#Preview("Transcript, dark") {
    NavigationStack { SessionsRootView(route: .transcript(id: "3f2a9c1e-7b4d-4c2a-9e51-0a8b6c1d2e3f", message: 6)) }
        .previewEnvironment()
        .preferredColorScheme(.dark)
}
