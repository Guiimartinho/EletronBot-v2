<#
.SYNOPSIS
  Imports one Altium project into KiCad 10 without anyone clicking (Windows only).

.DESCRIPTION
  kicad-cli can import an Altium PCB but not a schematic, so this script drives the
  KiCad project manager's "File > Import Non-KiCad Project > Altium Project" through
  Win32 messages:

    open dialog (the .PrjPcb) -> destination folder -> layer mapping (auto-match + OK)
    -> close the PCB and schematic editors answering "Save".

  KiCad opens its windows on the desktop while it runs: do not click them. Dialog
  titles are matched in English and Brazilian Portuguese; extend the patterns below
  for another UI language. Tested with KiCad 10.0.0.

  The result is the raw importer output (see postprocess_import.py for the fixes it
  needs).

.EXAMPLE
  .\import_altium.ps1 -PrjPcb C:\work\ServoDrive\ServoDrive.PrjPCB -OutDir C:\work\import\ServoDrive `
      -KiCad 'C:\Program Files\KiCad\10.0\bin\kicad.exe'
#>
param(
  [Parameter(Mandatory)] [string]$PrjPcb,   # Altium .PrjPcb (its .SchDoc/.PcbDoc next to it)
  [Parameter(Mandatory)] [string]$OutDir,   # new or empty folder for the KiCad project
  [string]$KiCad = "$env:ProgramFiles\KiCad\10.0\bin\kicad.exe",
  [int]$TimeoutSec = 300,
  [string]$LogFile = (Join-Path $env:TEMP 'kicad-altium-import.log')
)
$ErrorActionPreference = 'Stop'

if (-not ('KiCadImportWin32' -as [type])) {
  Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class KiCadImportWin32 {
    [DllImport("user32.dll")] static extern IntPtr GetMenu(IntPtr hWnd);
    [DllImport("user32.dll")] static extern int GetMenuItemCount(IntPtr hMenu);
    [DllImport("user32.dll")] static extern IntPtr GetSubMenu(IntPtr hMenu, int nPos);
    [DllImport("user32.dll")] static extern uint GetMenuItemID(IntPtr hMenu, int nPos);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetMenuString(IntPtr hMenu, uint id, StringBuilder s, int n, uint flags);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageW")] static extern IntPtr SendMessageStr(IntPtr hWnd, uint msg, IntPtr wParam, string lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageW")] static extern IntPtr SendMessageSb(IntPtr hWnd, uint msg, IntPtr wParam, StringBuilder lParam);
    delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr lParam);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc f, IntPtr lParam);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr hWnd, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern int GetDlgCtrlID(IntPtr hWnd);
    [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr hWnd);

    public const uint WM_CLOSE = 0x0010, WM_COMMAND = 0x0111, BM_CLICK = 0x00F5;
    const uint WM_SETTEXT = 0x000C, WM_GETTEXT = 0x000D, WM_INITMENUPOPUP = 0x0117, MF_BYPOSITION = 0x400;

    // Command id of the first menu item whose text contains `text` (wx fills menus on WM_INITMENUPOPUP).
    public static uint MenuId(IntPtr hWnd, string text) { return Find(hWnd, GetMenu(hWnd), text); }
    static uint Find(IntPtr hWnd, IntPtr menu, string text) {
        SendMessage(hWnd, WM_INITMENUPOPUP, menu, IntPtr.Zero);
        for (int i = 0; i < GetMenuItemCount(menu); i++) {
            var sb = new StringBuilder(512);
            GetMenuString(menu, (uint)i, sb, 512, MF_BYPOSITION);
            IntPtr sub = GetSubMenu(menu, i);
            if (sub != IntPtr.Zero) { uint r = Find(hWnd, sub, text); if (r != 0) return r; }
            else if (sb.ToString().Replace("&", "").IndexOf(text, StringComparison.OrdinalIgnoreCase) >= 0) return GetMenuItemID(menu, i);
        }
        return 0;
    }
    public static List<IntPtr> Windows(uint pid) {
        var list = new List<IntPtr>();
        EnumWindows((h, l) => { uint p; GetWindowThreadProcessId(h, out p); if (p == pid && IsWindowVisible(h)) list.Add(h); return true; }, IntPtr.Zero);
        return list;
    }
    public static List<IntPtr> Children(IntPtr parent) {
        var list = new List<IntPtr>();
        EnumChildWindows(parent, (h, l) => { list.Add(h); return true; }, IntPtr.Zero);
        return list;
    }
    public static string ClassOf(IntPtr h) { var sb = new StringBuilder(256); GetClassName(h, sb, 256); return sb.ToString(); }
    public static string TitleOf(IntPtr h) { var sb = new StringBuilder(512); GetWindowText(h, sb, 512); return sb.ToString(); }
    public static string TextOf(IntPtr h) { var sb = new StringBuilder(2048); SendMessageSb(h, WM_GETTEXT, (IntPtr)2048, sb); return sb.ToString(); }
    public static void SetText(IntPtr h, string t) { SendMessageStr(h, WM_SETTEXT, IntPtr.Zero, t); }
    // File-name box of a common file/folder dialog.
    public static IntPtr FileNameEdit(IntPtr dlg) {
        foreach (var h in Children(dlg))
            if (ClassOf(h) == "Edit" && IsWindowVisible(h) && ClassOf(GetParent(h)) == "ComboBox") return h;
        foreach (var h in Children(dlg)) {
            int id = GetDlgCtrlID(h);
            if (ClassOf(h) == "Edit" && IsWindowVisible(h) && (id == 1148 || id == 1152 || id == 1001)) return h;
        }
        return IntPtr.Zero;
    }
}
'@
}
$W = [KiCadImportWin32]

function Log($m) { $l = '{0:HH:mm:ss} {1}' -f (Get-Date), $m; Add-Content -Path $LogFile -Value $l -Encoding utf8; Write-Host $l }
function Buttons([IntPtr]$h) {
  foreach ($c in $W::Children($h)) {
    if ($W::ClassOf($c) -eq 'Button' -and $W::IsWindowVisible($c)) { [pscustomobject]@{ H = $c; Text = $W::TextOf($c) } }
  }
}
function Texts([IntPtr]$h) {
  ($W::Children($h) | Where-Object { $W::ClassOf($_) -eq 'Static' } | ForEach-Object { $W::TextOf($_) } | Where-Object { $_ }) -join ' | '
}
function Click([IntPtr]$b) { [void]$W::PostMessage($b, $W::BM_CLICK, [IntPtr]::Zero, [IntPtr]::Zero) }
function Confirm-Dialog([IntPtr]$d) { [void]$W::PostMessage($d, $W::WM_COMMAND, [IntPtr]1, [IntPtr]::Zero) }   # IDOK
function Dialogs([uint32]$procId) { $W::Windows($procId) | Where-Object { $W::ClassOf($_) -eq '#32770' } }
function Wait-Dialog([uint32]$procId, [hashtable]$known, [int]$sec = 30) {
  for ($i = 0; $i -lt $sec * 4; $i++) {
    foreach ($h in Dialogs $procId) { if (-not $known.ContainsKey("$h")) { $known["$h"] = 1; return $h } }
    Start-Sleep -Milliseconds 250
  }
  throw "no new dialog within $sec s"
}
function Wait-Edit([IntPtr]$dlg) {
  for ($i = 0; $i -lt 40; $i++) { $e = $W::FileNameEdit($dlg); if ($e -ne [IntPtr]::Zero) { return $e }; Start-Sleep -Milliseconds 250 }
  throw 'file name box not found'
}

if (-not (Test-Path $KiCad)) { throw "kicad.exe not found: $KiCad (pass -KiCad)" }
$PrjPcb = (Resolve-Path $PrjPcb).Path
New-Item -ItemType Directory -Force $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path
if (Get-ChildItem $OutDir -Force) { throw "output folder is not empty: $OutDir" }

# KiCad needs a project open before the import menu is enabled: use a throwaway one.
$scratch = Join-Path $env:TEMP ('kicad-import-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory $scratch | Out-Null
$dummy = Join-Path $scratch 'placeholder.kicad_pro'
Set-Content -Path $dummy -Value '{"meta":{"filename":"placeholder.kicad_pro","version":3}}' -Encoding ascii

$proc = Start-Process -FilePath $KiCad -ArgumentList "`"$dummy`"" -PassThru
$ok = $false
try {
  for ($i = 0; $i -lt 120; $i++) { Start-Sleep -Milliseconds 500; $proc.Refresh(); if ($proc.MainWindowHandle -ne 0 -and $proc.MainWindowTitle -match 'KiCad') { break } }
  Log "kicad pid=$($proc.Id): import $PrjPcb"
  Start-Sleep -Seconds 1
  $known = @{}
  $id = $W::MenuId($proc.MainWindowHandle, 'Projeto Altium'); if ($id -eq 0) { $id = $W::MenuId($proc.MainWindowHandle, 'Altium Project') }
  if ($id -eq 0) { throw 'menu item "Altium Project" not found' }
  [void]$W::PostMessage($proc.MainWindowHandle, $W::WM_COMMAND, [IntPtr]$id, [IntPtr]::Zero)

  $source = Wait-Dialog $proc.Id $known
  $W::SetText((Wait-Edit $source), $PrjPcb)
  Confirm-Dialog $source
  Log '  source chosen'

  $target = Wait-Dialog $proc.Id $known
  Start-Sleep -Milliseconds 500
  $W::SetText((Wait-Edit $target), $OutDir)
  Confirm-Dialog $target
  $lastAct = @{ "$target" = Get-Date }
  Log "  destination: $OutDir"

  # The folder picker sometimes only opens the typed folder and needs a second "Select Folder";
  # the loop below presses it again while it stays open, and answers the other dialogs.
  $t0 = Get-Date; $handled = @{}; $closing = $false; $pcbSeenAt = $null
  while (((Get-Date) - $t0).TotalSeconds -lt $TimeoutSec) {
    foreach ($h in Dialogs $proc.Id) {
      if ($handled.ContainsKey("$h")) { continue }
      $title = $W::TitleOf($h)
      $btns = @(Buttons $h)
      $recent = $lastAct.ContainsKey("$h") -and ((Get-Date) - $lastAct["$h"]).TotalSeconds -lt 3
      if ($title -match 'Destino do projeto|Project Destination') {
        if (-not $recent) { $lastAct["$h"] = Get-Date; Confirm-Dialog $h; Log '  destination dialog still open: Select Folder again' }
      }
      elseif ($title -match 'mapeamento das camadas|Imported Layers') {
        if (-not $recent) {
          $lastAct["$h"] = Get-Date
          $auto = $btns | Where-Object { $_.Text -match 'autom|Auto' } | Select-Object -First 1
          $okb = $btns | Where-Object { $_.Text -match '^&?OK$' } | Select-Object -First 1
          if ($auto) { Click $auto.H; Start-Sleep -Milliseconds 800 }
          if ($okb) { Click $okb.H }
          Log '  layer mapping: auto-match + OK'
        }
      }
      elseif ($title -match 'salvar as altera|Save changes') {
        $b = $btns | Where-Object { $_.Text -match 'Salvar|Save' } | Select-Object -First 1
        Log "  save prompt: $(Texts $h)"
        if ($b) { Click $b.H }
        $handled["$h"] = 1
      }
      elseif ($title -match 'Carregar|Load|Import') { }   # progress windows
      else {
        Log "  dialog '$title': $(Texts $h) | buttons: $(($btns | ForEach-Object { $_.Text }) -join ', ')"
        if ($title -match 'Confirma') { $b = $btns | Where-Object { $_.Text -match 'N.o$|^&?No$' } | Select-Object -First 1; if ($b) { Click $b.H } }
        elseif ($btns.Count -eq 1) { Click $btns[0].H }
        $handled["$h"] = 1
      }
    }
    $frames = $W::Windows([uint32]$proc.Id) | Where-Object { $W::ClassOf($_) -eq 'wxWindowNR' }
    $pcb = $frames | Where-Object { $W::TitleOf($_) -match 'Editor da PCI|PCB Editor' } | Select-Object -First 1
    $sch = $frames | Where-Object { $W::TitleOf($_) -match 'Editor esquem|Schematic Editor' } | Select-Object -First 1
    $busy = @(Dialogs $proc.Id).Count -gt 0
    if ($pcb -and -not $pcbSeenAt) { $pcbSeenAt = Get-Date; Log '  PCB editor open' }
    if ($pcbSeenAt -and -not $busy -and -not $closing -and ((Get-Date) - $pcbSeenAt).TotalSeconds -gt 5) {
      $closing = $true
      Log '  closing the editors to save'
      [void]$W::PostMessage($pcb, $W::WM_CLOSE, [IntPtr]::Zero, [IntPtr]::Zero)
    }
    if ($closing -and -not $pcb -and $sch -and -not $busy) {
      [void]$W::PostMessage($sch, $W::WM_CLOSE, [IntPtr]::Zero, [IntPtr]::Zero)
      Start-Sleep -Milliseconds 500
    }
    if ($closing -and -not $pcb -and -not $sch -and -not $busy) { $ok = $true; break }
    Start-Sleep -Milliseconds 500
  }
  if (-not $ok) { throw "timed out after $TimeoutSec s waiting for the import" }
  Log "  saved: $((Get-ChildItem $OutDir -Filter '*.kicad_*' | ForEach-Object Name) -join ', ')"
}
finally {
  if (-not $proc.HasExited) {
    [void]$W::PostMessage($proc.MainWindowHandle, $W::WM_CLOSE, [IntPtr]::Zero, [IntPtr]::Zero)
    if (-not $proc.WaitForExit(10000)) { $proc.Kill(); [void]$proc.WaitForExit(5000) }
  }
  Remove-Item -Recurse -Force $scratch -ErrorAction SilentlyContinue
}
