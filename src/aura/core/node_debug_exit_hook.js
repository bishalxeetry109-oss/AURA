"use strict";

// Preloaded into the debugged Node process. An attached inspector keeps the
// event loop alive after the script finishes; exit cleanly when there is
// nothing left to do so the bridge can report the session as finished.
process.on("beforeExit", () => {
  process.exit(process.exitCode || 0);
});
