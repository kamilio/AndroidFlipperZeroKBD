import Cocoa
final class Target: NSObject, NSApplicationDelegate, NSTextViewDelegate {
 var window:NSWindow!;var text:NSTextView!
 let repo=CommandLine.arguments[1]
 let sample="Agent keyboard test: " + String((32...126).map {Character(UnicodeScalar($0)! )})
 func applicationDidFinishLaunching(_ n:Notification) {
  window=NSWindow(contentRect:NSRect(x:0,y:0,width:820,height:250),styleMask:[.titled,.closable],backing:.buffered,defer:false)
  window.title="Agent Keyboard — USB typing test"
  text=NSTextView(frame:NSRect(x:0,y:0,width:820,height:250));text.isRichText=false
  text.isAutomaticQuoteSubstitutionEnabled=false;text.isAutomaticDashSubstitutionEnabled=false
  text.isAutomaticTextReplacementEnabled=false;text.isAutomaticSpellingCorrectionEnabled=false
  text.font=NSFont.monospacedSystemFont(ofSize:17,weight:.regular);text.delegate=self
  window.contentView=text;window.center();window.makeKeyAndOrderFront(nil);window.makeFirstResponder(text)
  NSApp.activate(ignoringOtherApps:true)
  print("READY: isolated USB text target");fflush(stdout)
  DispatchQueue.main.asyncAfter(deadline:.now()+45){print("Target closed after 45s");fflush(stdout);NSApp.terminate(nil)}
 }
 func textDidChange(_ n:Notification){
  try? text.string.write(toFile:repo+"/dist/hardware-output.txt",atomically:true,encoding:.utf8)
  if text.string==sample{print("PASS all 95 printable ASCII characters received through USB");fflush(stdout);NSApp.terminate(nil)}
 }
}
let app=NSApplication.shared;let delegate=Target();app.delegate=delegate;app.setActivationPolicy(.regular);app.run()
