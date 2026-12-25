# iPhone app shell (empty on purpose)

An iPhone app with one screen and one fixed sentence. It has no feature, no network, no permission, no signing and no
link to the Android app. Its only job is to show that an iPhone build works on GitHub's free Mac computers before any
real screen is written.

| File | What |
|:--|:--|
| `ErpShell/ErpShellApp.swift` | The one screen (SwiftUI) |
| `ErpShell.xcodeproj/project.pbxproj` | The Xcode project, written by hand as plain text so it can be reviewed; no project generator is needed. A new Swift file needs an entry here (Xcode adds it when the file is added there) |
| `.github/workflows/ios.yml` (top folder) | The build on GitHub |

The app id `com.example.erp.ios`, version 0.0.1 and iOS 17.0 as the oldest system are placeholders, not decisions.

## How the build starts

- By itself, on a push or pull request that changes `mobile-native/ios/` or `.github/workflows/ios.yml`.
- By hand: GitHub, Actions, "iPhone app shell", Run workflow (GitHub offers this once the file is on the main branch).

It runs on `macos-15` with the runner's default Xcode (a released version, never a beta) and builds for the iPhone
Simulator only. The result cannot be installed on an iPhone.

On a Mac: open `ErpShell.xcodeproj` in Xcode 16 or newer, or run the `xcodebuild` line from the workflow.

## The shared Kotlin rules are not built for iPhone yet

`mobile-native/core` has no iPhone target today. The job `shared-core` in the workflow is written for that day and is
switched off; the comment above it says how to switch it on. Until then GitHub shows it as skipped, which means "not
done", not "passed".
