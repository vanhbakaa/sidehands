# Plain WinForms target: every control reports what reached it in the window title. Opens behind the other windows.
Add-Type -AssemblyName System.Windows.Forms
Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition 'public class QuietForm : System.Windows.Forms.Form { protected override bool ShowWithoutActivation { get { return true; } } }'
$f = New-Object QuietForm -Property @{ Text = "form$($args[0]) "; Width = 520; Height = 420; StartPosition = 'Manual'; Left = [int]$args[0]; Top = 60 }
$x = $args[0]
$t = New-Object Windows.Forms.TextBox -Property @{ Left = 20; Top = 20; Width = 300; AccessibleName = 'Name' }
$b = New-Object Windows.Forms.Button -Property @{ Left = 20; Top = 60; Width = 120; Text = 'Save' }
$p = New-Object Windows.Forms.Panel -Property @{ Left = 160; Top = 60; Width = 120; Height = 40; BackColor = 'Teal' }
$q = New-Object Windows.Forms.Button -Property @{ Left = 300; Top = 60; Width = 120; Text = 'Ask' }
$c = New-Object Windows.Forms.CheckBox -Property @{ Left = 20; Top = 110; Width = 200; Text = 'Agree' }
$d = New-Object Windows.Forms.Button -Property @{ Left = 300; Top = 110; Width = 120; Text = 'Locked'; Enabled = $false }
$l = New-Object Windows.Forms.ListBox -Property @{ Left = 20; Top = 150; Width = 300; Height = 180 }
$n = New-Object Windows.Forms.Button -Property @{ Left = 340; Top = 150; Width = 120; Text = 'Second' }
1..80 | ForEach-Object { [void]$l.Items.Add("row $_") }
$script:save = 0; $script:panel = 0; $script:keys = ''; $script:ask = ''
$show = { $f.Text = "form$x save=$save panel=$panel ask=$ask agree=$($c.Checked) top=$($l.TopIndex) text=$($t.Text) keys=$keys" }
$b.Add_Click({ $script:save++; & $show }); $p.Add_MouseDown({ $script:panel++; & $show })
$q.Add_Click({ $script:ask = [Windows.Forms.MessageBox]::Show($f, 'Go on?', 'question', 'YesNo'); & $show })
$n.Add_Click({
    $script:o = New-Object QuietForm -Property @{ Text = 'second '; Width = 300; Height = 120; StartPosition = 'Manual'; Left = [int]$x; Top = 500 }
    $script:u = New-Object Windows.Forms.TextBox -Property @{ Left = 20; Top = 20; Width = 200; AccessibleName = 'Note' }
    $u.Add_TextChanged({ $o.Text = "second $($u.Text)" }); $o.Controls.Add($u); $o.Show() })
$c.Add_CheckedChanged($show); $t.Add_TextChanged($show)
$t.Add_KeyDown({ param($s, $e) if ($e.Control -and $e.KeyCode -ne 'ControlKey') { $script:keys += "C-$($e.KeyCode) "; & $show; if ($e.KeyCode -eq 'A') { $t.SelectAll() } } })
$tm = New-Object Windows.Forms.Timer -Property @{ Interval = 200 }; $tm.Add_Tick($show); $tm.Start()
$f.Controls.AddRange(@($t, $b, $p, $q, $c, $d, $l, $n))
$f.Add_FormClosed({ [Windows.Forms.Application]::Exit() })
$f.Show()
[Windows.Forms.Application]::Run()
