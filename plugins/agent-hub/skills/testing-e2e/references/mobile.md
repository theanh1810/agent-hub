# Mobile flow

1. **Device setup**: one device per batch; install `.app` / `.apk`; reset state between flows.
2. **Frameworks**: **Detox** (React Native): `device.launchApp({ newInstance, permissions, url })`, matchers `by.id` / `by.text`. **Maestro**: declarative YAML; deep links, biometric stubs, push. **Flutter**: § Flutter.
3. **Network capture (L3)**: Charles / `mitmproxy`, Detox `device.captureViewHierarchyString()` plus the native HTTP log, or a debug interceptor in the app.
4. **Mobile checks**, each action logged with the screen it reached: permissions; deep links (`device.openURL` / Maestro `openLink`); biometrics (`device.matchFace()` / `matchFinger()`); push; backgrounding (`device.sendToHome()` then resume); orientation (`device.setOrientation`).
5. **Evidence**: a screenshot at each assertion and on failure → `{workspace_root}/.cm-tmp/{task_id}/`, per `skills/testing-e2e/references/evidence-paths.md`.

## Flutter

A missing tool or device (`flutter`, `xcrun`, `adb`; to start an emulator also the `emulator` binary and an AVD) makes the case `skip` with that reason, never a pass; installing it is devops's.

### 1. Take one device

Record the state before starting anything, then pass that UDID or serial on every command; `booted` and `shutdown all` also hit devices this run does not own.

- **iOS**: `xcrun simctl list -j devices`. Reuse a `Booted` one; otherwise boot one with `xcrun simctl bootstatus "$UDID" -b` and note that the run booted it.
- **Android**: `adb devices`. Reuse a listed emulator in state `device`; otherwise start, as a background task, `emulator -avd <avd> -port <even port> -no-snapshot-save -no-boot-anim` on a port whose serial `emulator-<port>` is not listed (Android docs call the `emulator` tool deprecated). A taken port means no emulator starts, so the serial counts as the run's own only once it is listed and that task is still running.

`erase`, or a data wipe, is only for a device the run booted.

### 2. Drive the flows

- One flow per run: `flutter test integration_test/<file> -d <UDID or serial>`. Run the batch's files one after another on the same device; that they share one build is not established, so do not report it.
- A flow with no test file is a `missing_test_cases[]` entry.
- The exit code of `flutter test` is the result. `flutter drive` has exited 0 with failing tests (flutter/flutter issues 150358, 32028): read its log before trusting it.
- Maestro, when the repo already has flows: `maestro --device <id> test flow.yaml`. Its exit code contract is unverified, so read its report too; Flutter `Key`s are invisible to it.

### 3. Evidence per flow

- Exit code: `flutter test integration_test/<file> -d <id> > <evidence dir>/flow-<name>.log 2>&1; echo exit=$?`.
- Screenshot, to an absolute path: `xcrun simctl io "$UDID" screenshot <path>.png`, or `adb -s <serial> exec-out screencap -p > <path>.png`.
- Open the image. It must show the asserted screen; the app may be gone once the runner returns (unverified), so then capture while the flow still holds that screen. No screenshot of it: the screen is not proven and the case is not `pass`.
- A screenshot taken inside `integration_test` on Android needs `convertFlutterSurfaceToImage`.

### 4. Shut down

Only what this run started: `xcrun simctl shutdown "$UDID"` for a simulator it booted; for an emulator it started, `adb -s <serial> emu kill` (unverified: `adb help` lists only `emu COMMAND`), or stop that background task. A reused device stays up.
