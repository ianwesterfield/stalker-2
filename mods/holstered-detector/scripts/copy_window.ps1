$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$pasteDir = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\out'))
$pastes = [ordered]@{
    '1. WBP_HolsteredDetector_Options (Graph tab)' = 'WBP_HolsteredDetector_Options_EventGraph.t3d'
    '2. BP_HolsteredDetector (Event Graph)'        = 'BP_HolsteredDetector_EventGraph.t3d'
}

$form = [Windows.Forms.Form]::new()
$form.Text = 'Holstered Detector - Event Graphs'
$form.TopMost = $true
$form.AutoSize = $true
$form.AutoSizeMode = 'GrowAndShrink'
$form.Padding = [Windows.Forms.Padding]::new(10)

$flow = [Windows.Forms.FlowLayoutPanel]::new()
$flow.AutoSize = $true
$flow.FlowDirection = 'TopDown'
$flow.WrapContents = $false
$form.Controls.Add($flow)

$instructions = [Windows.Forms.Label]::new()
$instructions.AutoSize = $true
$instructions.Text = 'In each graph: select all, delete, then paste the matching copy.'
$flow.Controls.Add($instructions)

foreach ($asset in $pastes.Keys) {
    $row = [Windows.Forms.FlowLayoutPanel]::new()
    $row.AutoSize = $true
    $row.WrapContents = $false
    $button = [Windows.Forms.Button]::new()
    $button.Text = 'Copy'
    $button.Width = 140
    $button.Tag = Join-Path $pasteDir $pastes[$asset]
    $label = [Windows.Forms.Label]::new()
    $label.AutoSize = $true
    $label.Text = $asset

    if (-not (Test-Path -LiteralPath $button.Tag -PathType Leaf)) {
        $button.Enabled = $false
        $label.Text += ' (missing; run pipeline.ps1 -Setup)'
    }

    $button.Add_Click({
            param($sender, $eventArgs)

            try {
                $text = [IO.File]::ReadAllText($sender.Tag)
                $data = [Windows.Forms.DataObject]::new()
                $data.SetText($text)
                [Windows.Forms.Clipboard]::SetDataObject($data, $true, 10, 100)

                if (-not [string]::Equals([Windows.Forms.Clipboard]::GetText(), $text, [StringComparison]::Ordinal)) {
                    throw 'Clipboard contents did not match the graph. Try again.'
                }

                $sender.Text = 'Copied - checked'
                $sender.BackColor = [Drawing.Color]::LightGreen
            }
            catch {
                $sender.Text = 'Copy failed'
                $sender.BackColor = [Drawing.Color]::LightCoral
                [void][Windows.Forms.MessageBox]::Show($form, $_.Exception.Message, 'Holstered Detector')
            }
        })

    $row.Controls.Add($button)
    $row.Controls.Add($label)
    $flow.Controls.Add($row)
}

[void]$form.ShowDialog()
