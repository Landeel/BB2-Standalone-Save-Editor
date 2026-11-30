# Antivirus false positives

BB2Editor.exe is a Python program packed with PyInstaller. A few AI and heuristic engines on
VirusTotal flag PyInstaller programs in general, because malware is often packed the same way.
None of the detections name a malware family.

## What the build does to reduce them

- The PyInstaller bootloader is compiled from source on the build machine (`tools/build_bootloader.ps1`)
  instead of using the prebuilt one from pip, which is shared with a lot of malware.
- The exe carries version information (product name, description, version) and its own icon.
- UPX compression is turned off.

## Reporting a false positive

Contacts below are the ones VirusTotal lists for each vendor
(https://docs.virustotal.com/docs/false-positive-contacts). Re-scan on VirusTotal first; report
only engines that still flag the file. Send one email per vendor with the VirusTotal link.

| Engine on VirusTotal | Contact |
|---|---|
| Arctic Wolf | virustotal@arcticwolf.com |
| Deep Instinct | vt-fps-requests@deepinstinct.com |
| Bkav Pro | fpreport@bkav.com |
| SecureAge | https://www.secureage.com/contact-us |
| Skyhigh (SWG) | gatewayantimalwarefpsubmission@skyhighsecurity.com |
| SentinelOne | report@sentinelone.com |

### Email template

Subject: False positive: BB2Editor.exe (SHA-256 `<hash>`)

> Hello,
>
> Your engine flags BB2Editor.exe as `<detection name>` on VirusTotal:
> https://www.virustotal.com/gui/file/<hash>
>
> This is a false positive. BB2Editor is an open-source save editor for a Nintendo DS ROM hack,
> written in Python and packaged with PyInstaller. The full source code and the build script are
> public at https://github.com/Landeel/BB2-Standalone-Save-Editor, and the exe is published on
> that repository's Releases page.
>
> The program reads and writes the user's own save file. It only uses the network to check
> GitHub's releases API for a newer version of itself, if the user leaves that option on.
>
> Please review the file and remove the detection.
>
> Thank you.
