# SPDX-FileCopyrightText: 2026 JMF
# SPDX-License-Identifier: GPL-3.0-or-later

# Build-time tool only (Windows/.NET); the extension uses the bundled PNGs.
# Original vector diagrams, not copies of third-party charts or logos.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$assetDir = Join-Path (Split-Path $PSScriptRoot -Parent) 'modern_send2ue/assets/orientation'
New-Item -ItemType Directory -Force -Path $assetDir | Out-Null
$axes = @('X', 'Y', 'Z', '-X', '-Y', '-Z')
$colors = @{X = '#F16B73'; Y = '#8DD76B'; Z = '#65B5FF'}

function Vector([string]$axis) {
    $sign = if ($axis.StartsWith('-')) { -1.0 } else { 1.0 }
    switch ($axis.TrimStart('-')) {
        'X' { return ,@($sign, 0.0, 0.0) }
        'Y' { return ,@(0.0, $sign, 0.0) }
        'Z' { return ,@(0.0, 0.0, $sign) }
    }
}
function Project($v, [bool]$blender) {
    $x = if ($blender) { 0.78 * ($v[0] + $v[1]) } else { 0.78 * (-$v[0] + $v[1]) }
    $y = if ($blender) { 0.42 * ($v[0] - $v[1]) - $v[2] } else { 0.42 * ($v[0] + $v[1]) - $v[2] }
    return [System.Drawing.PointF]::new([float](128 + 90 * $x), [float](142 + 90 * $y))
}
function Line($g, $a, $b, [string]$color, [float]$width) {
    $pen = [System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml($color), $width)
    try { $g.DrawLine($pen, $a, $b) } finally { $pen.Dispose() }
}
function Arrow($g, $axis, [bool]$blender, [string]$color, [float]$width, [float]$length) {
    $v = Vector $axis
    $a = Project @(0, 0, 0) $blender
    $b = Project @(($v[0] * $length), ($v[1] * $length), ($v[2] * $length)) $blender
    $dx, $dy = ($b.X - $a.X), ($b.Y - $a.Y)
    $n = [Math]::Sqrt($dx * $dx + $dy * $dy)
    $ux, $uy = ($dx / $n), ($dy / $n)
    $end = [System.Drawing.PointF]::new($b.X - 15 * $ux, $b.Y - 15 * $uy)
    Line $g $a $end $color $width
    $points = [System.Drawing.PointF[]]@(
        $b,
        [System.Drawing.PointF]::new($end.X - 9 * $uy, $end.Y + 9 * $ux),
        [System.Drawing.PointF]::new($end.X + 9 * $uy, $end.Y - 9 * $ux)
    )
    $brush = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($color))
    try { $g.FillPolygon($brush, $points) } finally { $brush.Dispose() }
}
function Diagram([string]$name, [string]$forward, [string]$up, [bool]$blender) {
    $bitmap = [System.Drawing.Bitmap]::new(768, 768)
    $g = [System.Drawing.Graphics]::FromImage($bitmap)
    $font = [System.Drawing.Font]::new('Segoe UI', 17, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $format = [System.Drawing.StringFormat]::new()
    $format.Alignment = [System.Drawing.StringAlignment]::Center
    $format.LineAlignment = [System.Drawing.StringAlignment]::Center
    try {
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $g.ScaleTransform(3, 3)
        $g.Clear([System.Drawing.ColorTranslator]::FromHtml('#242B33'))
        foreach ($t in @(-1.0, -0.5, 0.0, 0.5, 1.0)) {
            Line $g (Project @(-1, $t, 0) $blender) (Project @(1, $t, 0) $blender) '#39434D' 0.8
            Line $g (Project @($t, -1, 0) $blender) (Project @($t, 1, 0) $blender) '#39434D' 0.8
        }
        foreach ($axis in @('X', 'Y', 'Z')) {
            $v = Vector $axis
            Line $g (Project @(0, 0, 0) $blender) (Project $v $blender) $colors[$axis] 2
        }
        # White arrow: facing direction. Gold arrow: top of the sample asset.
        Arrow $g $up $blender '#FFD477' 5 0.70
        Arrow $g $forward $blender '#F4F7FA' 10 0.83
        $labels = @('X', 'Y', 'Z', $forward, $up) | Select-Object -Unique
        foreach ($axis in $labels) {
            $v = Vector $axis
            $pos = Project @(($v[0] * 1.19), ($v[1] * 1.19), ($v[2] * 1.19)) $blender
            $brush = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($colors[$axis.TrimStart('-')]))
            $label = if ($axis.StartsWith('-')) { $axis } else { '+' + $axis }
            try { $g.DrawString($label, $font, $brush, $pos, $format) } finally { $brush.Dispose() }
        }
        $small = [System.Drawing.Bitmap]::new(256, 256)
        $sg = [System.Drawing.Graphics]::FromImage($small)
        try {
            $sg.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $sg.DrawImage($bitmap, 0, 0, 256, 256)
            $small.Save((Join-Path $assetDir ($name + '.png')), [System.Drawing.Imaging.ImageFormat]::Png)
        } finally { $sg.Dispose(); $small.Dispose() }
    } finally { $format.Dispose(); $font.Dispose(); $g.Dispose(); $bitmap.Dispose() }
}

Diagram 'blender' '-Y' 'Z' $true
foreach ($forward in $axes) {
    foreach ($up in $axes) {
        if ($forward.TrimStart('-') -ne $up.TrimStart('-')) {
            $name = 'ue_' + $forward.Replace('-', 'neg') + '_' + $up.Replace('-', 'neg')
            Diagram $name $forward $up $false
        }
    }
}
Write-Output "Built 25 orientation diagrams in $assetDir"
