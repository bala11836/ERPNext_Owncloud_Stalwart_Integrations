# iPhone app

## Purpose

The iPhone app, a module of its own beside the Android app (`mobile-native`). A fault here never holds up an Android release:
it has its own build, and the Android build reads nothing of this folder.

Today it is empty on purpose: one screen with one fixed sentence, no feature, no network, no permission, no signing. It is
there to show that an iPhone build works on GitHub's Mac computers; that build passed on 27 December 2026, for the simulator only. The app has never been on a real iPhone. It will use the shared rules (`shared-rules`) and never Android code;
it does not link them yet, because it has no screen that needs one.

## Contents

| Path | What |
|:--|:--|
| `ErpShell/ErpShellApp.swift` | The one screen (SwiftUI) |
| `ErpShell.xcodeproj/project.pbxproj` | The Xcode project, written by hand as plain text so it can be reviewed. A new Swift file needs an entry here (Xcode adds it when the file is added there) |
| `.github/workflows/ios.yml` (top folder) | The build on GitHub |

## Requirements

A Mac with Xcode 16 or newer. iOS 17.0 as the oldest system is a placeholder, not a decision.

## Reuse

Open `ErpShell.xcodeproj` in Xcode, or run the `xcodebuild` line of the workflow.

## Configuration

None. The app id `com.example.erp.ios` and version 0.0.1 are placeholders. An Apple team, a signing key and a server address
never belong in this repository.

## Tests

- `.github/workflows/ios.yml` builds the app for the iPhone Simulator, unsigned, on `macos-26`, and runs the shared rules'
  tests there. The result cannot be installed on an iPhone. It starts by hand or on a push of the branch it names, and is no
  part of the Android checks.
- `tests/test_phone_modules.py`: neither phone app uses anything of the other.

## Licenses

Our own code, AGPL-3.0-or-later like the repository. Nothing of others is in the app today; SwiftUI is a part of iOS. With
the shared rules come Kotlin's standard library and the Kotlin/Native runtime (`shared-rules/README.md`, Licenses).

## AI-assisted development

Written with Claude under the maintainers' direction and reviewed before it is merged.
