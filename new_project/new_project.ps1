# Creates <this folder>\PCB-xxxx - Name\rev0 with a schematic, a PCB and the
# Board Manager stamp. Works on Windows PowerShell 5.1, which Windows includes.
# build.py puts this script and the stamps into one .bat file.
$ErrorActionPreference = 'Stop'

$schStamp = @'
{{SCH_STAMP}}
'@
$pcbStamp = @'
{{PCB_STAMP}}
'@

$schematic = @'
(kicad_sch
	(version 20260306)
	(generator "eeschema")
	(generator_version "10.0")
	(uuid "@@UUID@@")
	(paper "A4")
	(title_block
		(title "@@BOARD@@")
		(date "@@DATE@@")
		(rev "0")
	)
	(lib_symbols)
	(sheet_instances
		(path "/"
			(page "1")
		)
	)
	(embedded_fonts no)
)
'@

$pcb = @'
(kicad_pcb
	(version 20260206)
	(generator "pcbnew")
	(generator_version "10.0")
	(general
		(thickness 1.6)
		(legacy_teardrops no)
	)
	(paper "A4")
	(title_block
		(title "@@BOARD@@")
		(date "@@DATE@@")
		(rev "0")
	)
	(layers
		(0 "F.Cu" signal)
		(2 "B.Cu" signal)
		(9 "F.Adhes" user "F.Adhesive")
		(11 "B.Adhes" user "B.Adhesive")
		(13 "F.Paste" user)
		(15 "B.Paste" user)
		(5 "F.SilkS" user "F.Silkscreen")
		(7 "B.SilkS" user "B.Silkscreen")
		(1 "F.Mask" user)
		(3 "B.Mask" user)
		(17 "Dwgs.User" user "User.Drawings")
		(19 "Cmts.User" user "User.Comments")
		(21 "Eco1.User" user "User.Eco1")
		(23 "Eco2.User" user "User.Eco2")
		(25 "Edge.Cuts" user)
		(27 "Margin" user)
		(31 "F.CrtYd" user "F.Courtyard")
		(29 "B.CrtYd" user "B.Courtyard")
		(35 "F.Fab" user)
		(33 "B.Fab" user)
		(39 "User.1" user)
		(41 "User.2" user)
		(43 "User.3" user)
		(45 "User.4" user)
	)
	(setup
		(pad_to_mask_clearance 0)
		(allow_soldermask_bridges_in_footprints no)
	)
	(embedded_fonts no)
)
'@

$project = @'
{
  "meta": {
    "filename": "@@STEM@@.kicad_pro",
    "version": 3
  },
  "pcbnew": {
    "page_layout_descr_file": "${KIPRJMOD}/board_manager_pcb.kicad_wks"
  },
  "schematic": {
    "meta": {
      "version": 1
    },
    "page_layout_descr_file": "${KIPRJMOD}/board_manager_sch.kicad_wks",
    "top_level_sheets": [
      {
        "filename": "@@STEM@@.kicad_sch",
        "name": "Root",
        "uuid": "@@UUID@@"
      }
    ]
  },
  "sheets": [
    [
      "@@UUID@@",
      "Root"
    ]
  ],
  "text_variables": {
    "BOARD": "@@BOARD@@",
    "BOARD_REV": "0"
  }
}
'@

function Get-NumberProblem([string]$text) {
    if ($text -notmatch '^(PCB-)?\d{1,6}$') { return 'Type a number, such as 3 or PCB-0003.' }
    $n = [int]($text -replace '\D', '')
    if ($used.ContainsKey($n)) { return "That number is already used by: $($used[$n])" }
}

function Get-NameProblem([string]$text) {
    if (-not $text) { return 'The name cannot be empty.' }
    if ($text -match '[<>:"/\\|?*\x00-\x1f]') { return 'These characters are not allowed: < > : " / \ | ? *' }
    if ($text -match '\$\{') { return 'The name cannot contain ${' }
    if ($text.EndsWith('.')) { return 'The name cannot end with a dot.' }
    if ($text -match '^PCB-\d' -or $text -match '\brev ?\d+[A-Za-z]?$') {
        return 'Type only the name. The PCB number and rev are added for you.'
    }
}

function Read-Valid([string]$prompt, [string]$default, [string]$check) {
    while ($true) {
        $text = "$(Read-Host $prompt)".Trim()
        if (-not $text) { $text = $default }
        $problem = & $check $text
        if (-not $problem) { return $text }
        Write-Host "  $problem" -ForegroundColor Yellow
    }
}

try {
    $base = $env:BM_FOLDER.TrimEnd('\', '/')
    $used = @{}
    Get-ChildItem -LiteralPath $base -Directory | ForEach-Object {
        if ($_.Name -match '^PCB[-_ ]?(\d{1,6})(?!\d)') { $used[[int]$Matches[1]] = $_.Name }
    }
    $next = 1
    if ($used.Count) { $next = [int]($used.Keys | Measure-Object -Maximum).Maximum + 1 }
    $suggested = 'PCB-{0:0000}' -f $next

    Write-Host ''
    Write-Host 'New KiCad project' -ForegroundColor Cyan
    Write-Host "Folder: $base"
    Write-Host ''
    $asked = -not $env:BM_NUMBER
    if ($asked) {
        $number = Read-Valid "PCB number (Enter for $suggested)" $suggested 'Get-NumberProblem'
        $name = Read-Valid 'Name, such as Stepper driver TMC5240' '' 'Get-NameProblem'
    } else {
        $number, $name = $env:BM_NUMBER.Trim(), "$env:BM_NAME".Trim()
        foreach ($problem in (Get-NumberProblem $number), (Get-NameProblem $name)) {
            if ($problem) { throw $problem }
        }
    }

    $board = 'PCB-{0:0000} - {1}' -f [int]($number -replace '\D', ''), $name
    $stem = "$board rev0"
    $boardDir = Join-Path $base $board
    $dir = Join-Path $boardDir 'rev0'
    if ((Join-Path $dir "$stem.kicad_pro").Length -gt 240) {
        throw 'The full path is too long for Windows. Use a shorter name.'
    }
    if (Test-Path -LiteralPath $boardDir) { throw "$board already exists." }

    if ($asked) {
        Write-Host ''
        Write-Host "This creates: $board\rev0"
        if ("$(Read-Host 'Continue? (Y/n)')".Trim() -match '^n') { Write-Host 'Nothing was created.'; exit 0 }
    }

    $uuid = [guid]::NewGuid().ToString()
    $date = (Get-Date).ToString('dd.MM.yyyy', [Globalization.CultureInfo]::InvariantCulture)
    $files = [ordered]@{
        'board_manager_sch.kicad_wks' = $schStamp
        'board_manager_pcb.kicad_wks' = $pcbStamp
        "$stem.kicad_sch"             = $schematic
        "$stem.kicad_pcb"             = $pcb
        "$stem.kicad_pro"             = $project
    }
    [void][IO.Directory]::CreateDirectory($dir)
    foreach ($file in $files.Keys) {
        $text = $files[$file].Replace('@@UUID@@', $uuid).Replace('@@DATE@@', $date)
        $text = $text.Replace('@@STEM@@', $stem).Replace('@@BOARD@@', $board)
        $text = $text.Replace("`r`n", "`n") + "`n"
        [IO.File]::WriteAllText((Join-Path $dir $file), $text, (New-Object Text.UTF8Encoding $false))
    }

    Write-Host ''
    Write-Host "Created $stem" -ForegroundColor Green
    if ($asked -and "$(Read-Host 'Open it in KiCad now? (Y/n)')".Trim() -notmatch '^n') {
        Invoke-Item -LiteralPath (Join-Path $dir "$stem.kicad_pro")
    }
    exit 0
} catch {
    Write-Host ''
    Write-Host "Error: $($_.Exception.Message)" -ForegroundColor Red
    if ($asked) { [void](Read-Host 'Press Enter to close') }
    exit 1
}
