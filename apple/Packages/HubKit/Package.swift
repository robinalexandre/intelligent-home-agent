// swift-tools-version: 6.2

import PackageDescription

let package = Package(
    name: "HubKit",
    defaultLocalization: "fr",
    platforms: [.iOS("27.0"), .macOS("27.0")],
    products: [
        .library(name: "HubCore", targets: ["HubCore"]),
        .library(name: "HubAPI", targets: ["HubAPI"]),
        .library(name: "HubStore", targets: ["HubStore"]),
        .library(name: "HubDesign", targets: ["HubDesign"]),
        .library(name: "HubIntents", targets: ["HubIntents"]),
        // Apple Health: what the iPhone and iPad app reads, type by type, and sends to the paired hub.
        .library(name: "HubHealth", targets: ["HubHealth"]),
        // Developer tools: the component gallery and the Mac snapshot helper, kept out of
        // HubDesign. The apps link the library in every configuration (XcodeGen has no
        // per-configuration package product) but only reach it in Debug (LineupApp).
        .library(name: "HubDesignGallery", targets: ["HubDesignGallery"]),
        // The fixtures ship in the app on purpose: `-HubMock 1` is the demo mode for
        // TestFlight and App Review, which cannot pair with a private hub (ARCHITECTURE §6).
        .library(name: "HubFixtures", targets: ["HubFixtures"]),
    ],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-markdown.git", from: "0.7.3"),
    ],
    targets: [
        .target(name: "HubCore", resources: [.process("Resources")]),
        .target(
            name: "HubFixtures",
            dependencies: ["HubCore"],
            path: "Tests/Fixtures",
            exclude: ["make_fixtures.py"],
            resources: [
                .copy("responses"), .copy("images"), .copy("meal-photos"), .copy("chat-files"), .copy("demo-words"),
            ]
        ),
        .target(name: "HubAPI", dependencies: ["HubCore", "HubFixtures"]),
        .target(name: "HubStore", dependencies: ["HubCore", "HubAPI"]),
        .target(
            name: "HubDesign",
            dependencies: ["HubCore", .product(name: "Markdown", package: "swift-markdown")],
            resources: [.process("Resources")]
        ),
        .target(name: "HubDesignGallery", dependencies: ["HubDesign"]),
        .target(name: "HubIntents", dependencies: ["HubCore", "HubAPI", "HubStore", "HubDesign"]),
        .target(name: "HubHealth", dependencies: ["HubCore", "HubAPI"]),
        .testTarget(name: "HubCoreTests", dependencies: ["HubCore", "HubFixtures"]),
        .testTarget(name: "HubAPITests", dependencies: ["HubAPI", "HubCore", "HubFixtures"]),
        .testTarget(name: "HubStoreTests", dependencies: ["HubStore", "HubAPI", "HubCore", "HubFixtures"]),
        .testTarget(name: "HubDesignTests", dependencies: ["HubDesign", "HubDesignGallery"]),
        .testTarget(name: "HubHealthTests", dependencies: ["HubHealth", "HubAPI", "HubCore"]),
        .testTarget(name: "HubIntentsTests", dependencies: ["HubIntents", "HubStore", "HubAPI", "HubCore", "HubFixtures"]),
    ],
    swiftLanguageModes: [.v6]
)
