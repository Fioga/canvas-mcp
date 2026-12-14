// The setup window: token_window.html in a native macOS window with no title bar.
// Run by server.py --setup with JavaScript for Automation (built into macOS):
//   osascript -l JavaScript token_window.js /path/to/token_window.html
// Prints "OK:<token>" or "CANCEL" for server.py, which never shows the token anywhere.
ObjC.import('Cocoa');
ObjC.import('WebKit');

function run(argv) {
  const app = $.NSApplication.sharedApplication;
  app.setActivationPolicy($.NSApplicationActivationPolicyAccessory);

  // A bare Cocoa process has no Edit menu, and Cmd+V goes through it.
  const bar = $.NSMenu.alloc.init, holder = $.NSMenuItem.alloc.init, edit = $.NSMenu.alloc.initWithTitle('Edit');
  [['Undo', 'undo:', 'z'], ['Cut', 'cut:', 'x'], ['Copy', 'copy:', 'c'], ['Paste', 'paste:', 'v'], ['Select All', 'selectAll:', 'a']]
    .forEach(([t, a, k]) => edit.addItemWithTitleActionKeyEquivalent(t, a, k));
  holder.setSubmenu(edit);
  bar.addItem(holder);
  app.setMainMenu(bar);

  let result = 'CANCEL';
  ObjC.registerSubclass({
    name: 'CanvasTokenHandler',
    methods: {
      'userContentController:didReceiveScriptMessage:': {
        types: ['void', ['id', 'id']],
        implementation: function (controller, message) {
          result = ObjC.unwrap(message.body);
          $.NSApp.stopModal;
        },
      },
    },
  });
  const config = $.WKWebViewConfiguration.alloc.init;
  config.userContentController.addScriptMessageHandlerName($.CanvasTokenHandler.alloc.init, 'canvas');

  const W = 440, H = 360;
  const win = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer(
    $.NSMakeRect(0, 0, W, H), $.NSWindowStyleMaskTitled | $.NSWindowStyleMaskFullSizeContentView,
    $.NSBackingStoreBuffered, false);
  win.titlebarAppearsTransparent = true;
  win.titleVisibility = $.NSWindowTitleHidden;
  win.movableByWindowBackground = true;
  win.releasedWhenClosed = false;
  [$.NSWindowCloseButton, $.NSWindowMiniaturizeButton, $.NSWindowZoomButton]
    .forEach((b) => { win.standardWindowButton(b).hidden = true; });
  win.backgroundColor = $.NSColor.colorWithSRGBRedGreenBlueAlpha(26 / 255, 26 / 255, 29 / 255, 1);  // no white flash
  win.appearance = $.NSAppearance.appearanceNamed($.NSAppearanceNameDarkAqua);
  win.level = $.NSFloatingWindowLevel;  // stays above the browser while they copy the token

  const web = $.WKWebView.alloc.initWithFrameConfiguration($.NSMakeRect(0, 0, W, H), config);
  web.setValueForKey($.NSNumber.numberWithBool(false), 'drawsBackground');
  web.autoresizingMask = $.NSViewWidthSizable | $.NSViewHeightSizable;
  win.contentView = web;
  const page = $.NSURL.fileURLWithPath(argv[0]);
  web.loadFileURLAllowingReadAccessToURL(page, page);

  // right side of the screen, so it never covers the Canvas page's buttons
  const screen = $.NSScreen.mainScreen.visibleFrame;
  win.setFrameOrigin($.NSMakePoint(screen.origin.x + screen.size.width - W - 48,
                                   screen.origin.y + (screen.size.height - H) / 2));
  win.makeKeyAndOrderFront(null);
  app.activateIgnoringOtherApps(true);
  if (argv[1]) {  // self-test: press a button the way a person would, after the page has loaded
    const press = { ok: "t=document.getElementById('token');t.value='1234~testtokentesttokentest';t.dispatchEvent(new Event('input'));document.getElementById('connect').click()",
                    cancel: "document.getElementById('cancel').click()", escape: "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))" }[argv[1]];
    const timer = $.NSTimer.timerWithTimeIntervalRepeatsBlock(2.5, false, () => web.evaluateJavaScriptCompletionHandler(press, null));
    $.NSRunLoop.currentRunLoop.addTimerForMode(timer, $.NSRunLoopCommonModes);
  }
  app.runModalForWindow(win);
  win.orderOut(null);
  return result;
}
