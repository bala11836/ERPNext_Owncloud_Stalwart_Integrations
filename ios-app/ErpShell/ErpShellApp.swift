import SwiftUI

/// The empty iPhone app: one screen with a fixed sentence. No feature, no network, no permission (README.md).
@main
struct ErpShellApp: App {
    var body: some Scene {
        WindowGroup {
            Text("This app is empty. It only shows that the build works.")
                .multilineTextAlignment(.center)
                .padding()
        }
    }
}
