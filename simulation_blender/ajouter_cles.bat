@echo off
rem Enregistre les cles des IA dans les variables d'environnement de ton compte Windows.
rem Rien n'est ecrit dans un fichier et la saisie est masquee.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Write-Host 'Colle chaque cle puis appuie sur Entree. Entree seule = passer.'; foreach ($k in @(@('Claude','ANTHROPIC_API_KEY'),@('ChatGPT','OPENAI_API_KEY'),@('DeepSeek','DEEPSEEK_API_KEY'))) { $etat = if ([Environment]::GetEnvironmentVariable($k[1],'User')) { 'deja enregistree' } else { 'absente' }; $s = Read-Host ($k[0] + ' (' + $etat + ')') -AsSecureString; $v = (New-Object System.Net.NetworkCredential('', $s)).Password.Trim(); if ($v) { [Environment]::SetEnvironmentVariable($k[1], $v, 'User'); Write-Host '   enregistree' } }; Write-Host 'Termine. Tu peux relancer la simulation.'"
pause
