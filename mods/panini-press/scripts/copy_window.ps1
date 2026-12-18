$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing

$pasteDir = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..\build\panini-press'))
$pastes = [ordered]@{
    '1. WBP_PaniniPress_Options (Graph tab)' = 'WBP_PaniniPress_Options_EventGraph.t3d'
    '2. BP_PaniniPress'                      = 'BP_PaniniPress_EventGraph.t3d'
}

$form = [Windows.Forms.Form]::new()
$form.Text = 'Panini Press - Event Graphs'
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
$instructions.Text = 'In each Event Graph: select all, delete, then paste the matching copy.'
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
                [void][Windows.Forms.MessageBox]::Show($form, $_.Exception.Message, 'Panini Press')
            }
        })
    $row.Controls.Add($button)
    $row.Controls.Add($label)
    $flow.Controls.Add($row)
}

[void]$form.ShowDialog()
