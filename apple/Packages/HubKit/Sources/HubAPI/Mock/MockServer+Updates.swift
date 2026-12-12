import Foundation
import HubCore

extension MockServer {
    /// `GET`/`PUT /updates`, `POST /updates/check`, `POST /updates/install` (hub-api.md §24): the
    /// server's own checks. An install moves one step at each read: fetching, restarting,
    /// checking, done, and the version running is then the one installed.
    func updatesRoute(_ request: MockRequest, parts: [String]) throws(APIError) -> MockResponse {
        switch (request.method, parts.count) {
        case ("GET", 1):
            advanceInstall()
            return .json(db.updates)
        case ("PUT", 1):
            db.updates.mode = try request.decode(UpdateModeRequest.self).mode
            return .json(db.updates)
        case ("POST", 2) where parts[1] == "check":
            db.updates.checkedAt = db.clock.now
            return .json(db.updates)
        case ("POST", 2) where parts[1] == "install":
            let version = try request.decode(UpdateInstallRequest.self).version
            guard ServerVersion.parse(version) != nil else {
                throw .invalid(field: "version", detail: "version is MAJOR.MINOR.PATCH.")
            }
            guard db.updates.latest?.version == version else { throw conflict("not_latest") }
            guard db.updates.installable else { throw conflict("not_set_up") }
            guard !db.updates.isInstalling else { throw conflict("busy") }
            db.updates = db.updates.starting(version)
            return .json(db.updates, status: 202)
        default:
            throw .notFound
        }
    }

    private func conflict(_ code: String) -> APIError {
        .server(status: 409, code: code, detail: code)
    }

    private func advanceInstall() {
        guard var status = db.updates.status, !status.state.isFinal, let version = status.version else { return }
        switch status.state {
        case .fetching:
            status.state = .restarting
        case .restarting:
            status.state = .checking
        default:
            status.state = .done
            db.updates.current = version
            db.updates.latest = nil
            db.updates.installing = false
        }
        status.at = Instant.format(db.clock.now)
        db.updates.status = status
    }

    /// How an earlier install ended, as the server keeps it, for tests of what the screen shows.
    public func setUpdateStatus(_ status: UpdateStatus?) {
        db.updates.status = status
    }
}
