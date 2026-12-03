# Native Windows test stand (WinForms) for UI Automation checks: edit box, checkbox, button.
# Run: powershell -NoProfile -ExecutionPolicy Bypass -File stand_winforms.ps1
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = "DesktopPilot UIA Stand"
$form.Size = New-Object System.Drawing.Size(560, 420)
$form.StartPosition = "Manual"
$form.Location = New-Object System.Drawing.Point(160, 120)

$editor = New-Object System.Windows.Forms.TextBox
$editor.Multiline = $true
$editor.AcceptsReturn = $true
$editor.ScrollBars = "Vertical"
$editor.Name = "editor"
$editor.AccessibleName = "Editor"
$editor.Location = New-Object System.Drawing.Point(12, 12)
$editor.Size = New-Object System.Drawing.Size(520, 220)
$form.Controls.Add($editor)

$check = New-Object System.Windows.Forms.CheckBox
$check.Text = "Option"
$check.Name = "option"
$check.Location = New-Object System.Drawing.Point(12, 245)
$check.AutoSize = $true
$form.Controls.Add($check)

$script:applied = 0
$label = New-Object System.Windows.Forms.Label
$label.Text = "applied: 0"
$label.Name = "status"
$label.AutoSize = $true
$label.Location = New-Object System.Drawing.Point(140, 290)
$form.Controls.Add($label)

$button = New-Object System.Windows.Forms.Button
$button.Text = "Apply"
$button.Name = "apply"
$button.Location = New-Object System.Drawing.Point(12, 284)
$button.Add_Click({ $script:applied++; $label.Text = "applied: $script:applied" })
$form.Controls.Add($button)

$form.Add_Shown({ $form.Activate(); $editor.Focus() })
[void]$form.ShowDialog()
