# Tour Guide: Checking BIOS and EC Versions

This tour guide demonstrates a real peforth interaction: asking the AI to check BIOS and Embedded Controller (EC) versions, proposing a read-only system query, requesting approval for an unsafe word, and reporting the result. The conversation below is reproduced verbatim.

## Conversation

```text
chat> 檢查 BIOS 的版本以及 EC 的版本
╭─ 👋 user ────────────────────────────────────────────────────╮
  檢查 BIOS 的版本以及 EC 的版本
╰─────────────────────────────────────── 2026-11-26 02:54:18 ──╯

[AI Tool] Searching dictionary for: 'Windows system hardware BIOS version EC firmware version PowerShell WMI CIM'...

[AI Proposes Forth Code]
Purpose: 以唯讀 PowerShell/CIM 查詢目前 Windows 電腦的 BIOS 資訊，並嘗試從標準 PnP 裝置資訊辨識 EC firmware 版本。
Source:
s" $bios = Get-CimInstance Win32_BIOS | Select-Object Manufacturer, SMBIOSBIOSVersion, Version, ReleaseDate; $bios | Format-List; $ec = Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'Embedded Controller|EC Firmware' }; if ($ec) { $ec | Select-Object Name, Manufacturer, PNPDeviceID | Format-List } else { 'EC firmware version: not exposed by standard PnP query' }" run_pwsh


[Security] Approval required — Word: run_pwsh
1. Allow Once
2. Trust this AI task
3. Deny this proposal
4. Cancel this AI task

Choose 1-4: 2

╭─ 🪄 peforth ────────────────────────── OpenAI │ gpt-6-luna ──╮
  查到的 BIOS 資訊：

  - **廠牌：** Predator
  - **BIOS 版本：** 1.06
  - **版本識別：** `ACRSYS - 1072009`
  - **發布日期：** 2025-12-26

  **EC 版本**無法透過這次查詢到的標準 Windows CIM／PnP 資訊確認；系統沒有公開可辨識的 EC firmware 版本欄位。
╰─────────────────────────────────────── 2026-11-26 02:54:32 ──╯
chat>
```

## What this demonstrates

- The AI searches the live Forth dictionary for relevant capabilities.
- It proposes Forth source that invokes a host PowerShell command through `run_pwsh`.
- Because `run_pwsh` is unsafe, peforth pauses and requests human approval before execution.
- The selected option, “Trust this AI task,” authorizes subsequent unsafe operations for that task.
- The query reports the BIOS details and clearly states that the EC firmware version was not available through the standard query.

The transcript above is kept verbatim; this explanatory section is tour-guide context.

## Try it

Go beyond the example by asking a question that cannot always be answered by one standard query:

1. Ask peforth to report the BIOS manufacturer, version, and release date, and to look for the EC version without changing any settings.
2. Ask it to distinguish facts returned by Windows from details it could not verify, and to say what evidence or vendor-specific tool would be needed for the missing detail.
3. Pick a different hardware detail—such as the computer model, processor, or installed memory—and ask for a read-only check. Ask peforth to name the source of each value rather than guessing.

Notice that a missing result is a useful finding: ask for the boundary of the query, not a confident-sounding substitute.
