# Opens the options of a WinMergeU.exe, shows each page, and closes both.
param($exe)
$ErrorActionPreference = 'Stop'
Add-Type @"
using System; using System.Runtime.InteropServices; using System.Text;
public static class W {
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string cls, string title);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr w, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w, out int pid);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr w, uint m, IntPtr wp, IntPtr lp);
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr w, uint m, IntPtr wp, IntPtr lp, uint flags, uint ms, out IntPtr r);
  public static string Title(IntPtr w) { var s = new StringBuilder(200); GetWindowText(w, s, 200); return s.ToString(); }
  public static void Post(IntPtr w, uint m, int wp) { PostMessage(w, m, (IntPtr)wp, IntPtr.Zero); }
  public static long Send(IntPtr w, uint m, int wp, long lp) {
    IntPtr r;
    if (SendMessageTimeout(w, m, (IntPtr)wp, (IntPtr)lp, 2, 10000, out r) == IntPtr.Zero) throw new Exception("WinMerge does not answer");
    return (long)r;
  }
  public static IntPtr Tree(IntPtr dialog) { return FindWindowEx(dialog, IntPtr.Zero, "SysTreeView32", null); }
  public static IntPtr Options(int pid) {
    int p; IntPtr w = IntPtr.Zero;
    while ((w = FindWindowEx(IntPtr.Zero, w, "#32770", null)) != IntPtr.Zero) {
      GetWindowThreadProcessId(w, out p);
      if (p == pid && Tree(w) != IntPtr.Zero) break;
    }
    return w;
  }
}
"@
function Wait-For($what, $test) {
  for ($i = 0; $i -lt 400; $i++) {
    if ($p.HasExited) { throw "WinMerge ended with $($p.ExitCode), waiting for $what" }
    if (& $test) { return }
    Start-Sleep -Milliseconds 50
  }
  throw "no $what"
}
$p = Start-Process $exe '-s- -noprefs' -PassThru
$null = $p.Handle
try {
  Wait-For 'the window' { $p.Refresh(); $p.MainWindowTitle }
  [W]::Post($p.MainWindowHandle, 0x111, 32786)                  # WM_COMMAND, ID_OPTIONS
  Wait-For 'the options' { [W]::Options($p.Id) -ne [IntPtr]::Zero }
  $dialog = [W]::Options($p.Id)
  $tree = [W]::Tree($dialog)
  $pages = @{}
  $item = [W]::Send($tree, 0x110A, 0, 0)                        # TVM_GETNEXTITEM, TVGN_ROOT
  while ($item) {
    [W]::Send($tree, 0x110B, 9, $item) | Out-Null               # TVM_SELECTITEM, TVGN_CARET
    Start-Sleep -Milliseconds 100
    $pages[[W]::Title($dialog)] = 1
    $item = [W]::Send($tree, 0x110A, 6, $item)                  # TVGN_NEXTVISIBLE
  }
  if ($pages.Count -lt 20) { throw "only $($pages.Count) pages" }
  [W]::Post($dialog, 0x111, 2)                                  # WM_COMMAND, IDCANCEL
  Wait-For 'the end of the options' { [W]::Options($p.Id) -eq [IntPtr]::Zero }
  [W]::Post($p.MainWindowHandle, 0x10, 0)                       # WM_CLOSE
  if (-not $p.WaitForExit(20000)) { throw 'WinMerge did not close' }
  if ($p.ExitCode) { throw "WinMerge ended with $($p.ExitCode)" }
  "PASS: options, $($pages.Count) pages"
} catch {
  "FAIL: options: $_"
  if (-not $p.HasExited) { $p.Kill() }
  exit 1
}
