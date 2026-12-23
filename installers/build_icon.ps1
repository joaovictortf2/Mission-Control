param([Parameter(Mandatory=$true)][string]$Source)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$root = Split-Path $PSScriptRoot -Parent
$inputPath = (Resolve-Path -LiteralPath $Source).Path
$image = [Drawing.Image]::FromFile($inputPath)
$sizes = @(16, 24, 32, 48, 64, 128, 256)
$frames = New-Object 'System.Collections.Generic.List[byte[]]'
try {
    if ($image.Width -lt 256 -or $image.Height -lt 256) { throw 'Use uma imagem original de pelo menos 256 x 256.' }
    foreach ($size in $sizes) {
        $bitmap = [Drawing.Bitmap]::new($size, $size, [Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $stream = New-Object IO.MemoryStream
        try {
            $graphics.Clear([Drawing.Color]::Transparent)
            $graphics.CompositingMode = [Drawing.Drawing2D.CompositingMode]::SourceCopy
            $graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $ratio = [Math]::Min($size / $image.Width, $size / $image.Height)
            $width = [single]($image.Width * $ratio); $height = [single]($image.Height * $ratio)
            $rect = [Drawing.RectangleF]::new([single](($size-$width)/2),[single](($size-$height)/2),$width,$height)
            $graphics.DrawImage($image, $rect)
            $bitmap.Save($stream, [Drawing.Imaging.ImageFormat]::Png)
            $frames.Add($stream.ToArray())
        } finally { $graphics.Dispose(); $bitmap.Dispose(); $stream.Dispose() }
    }
    $png = Join-Path $root 'src\mission-control-icon.png'
    $ico = Join-Path $root 'src\mission-control.ico'
    [IO.File]::WriteAllBytes($png, $frames[$frames.Count-1])
    $stream = [IO.File]::Create($ico); $writer = [IO.BinaryWriter]::new($stream)
    try {
        $writer.Write([uint16]0); $writer.Write([uint16]1); $writer.Write([uint16]$sizes.Count)
        $offset = 6 + ($sizes.Count * 16)
        for ($i=0; $i -lt $sizes.Count; $i++) {
            $dimension = if ($sizes[$i] -eq 256) { 0 } else { $sizes[$i] }
            $writer.Write([byte]$dimension); $writer.Write([byte]$dimension)
            $writer.Write([byte]0); $writer.Write([byte]0); $writer.Write([uint16]1); $writer.Write([uint16]32)
            $writer.Write([uint32]$frames[$i].Length); $writer.Write([uint32]$offset)
            $offset += $frames[$i].Length
        }
        foreach ($frame in $frames) { $writer.Write([byte[]]$frame) }
    } finally { $writer.Dispose(); $stream.Dispose() }
    Write-Output "PNG e ICO gerados: $png; $ico"
} finally { $image.Dispose() }
