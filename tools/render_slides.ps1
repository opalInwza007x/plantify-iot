# Export every slide of a .pptx to PNG using PowerPoint (for checking how the deck looks).
#   powershell -ExecutionPolicy Bypass -File tools\render_slides.ps1 slides\deck.pptx out_folder [width]
param([string]$Deck, [string]$OutDir, [int]$Width = 1280)
$Deck = (Resolve-Path $Deck).Path
New-Item -ItemType Directory -Force $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path
Get-ChildItem $OutDir -Filter "slide-*.png" | Remove-Item -Force
$app = New-Object -ComObject PowerPoint.Application
try {
    # ReadOnly, Untitled, WithWindow = false
    $pres = $app.Presentations.Open($Deck, -1, 0, 0)
    $h = [int]($Width * $pres.PageSetup.SlideHeight / $pres.PageSetup.SlideWidth)
    foreach ($s in $pres.Slides) {
        $name = Join-Path $OutDir ("slide-{0:D2}.png" -f $s.SlideIndex)
        $s.Export($name, "PNG", $Width, $h)
    }
    "exported $($pres.Slides.Count) slides to $OutDir"
    $pres.Close()
} finally {
    $app.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null
}
