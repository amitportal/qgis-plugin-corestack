# Publishing & Sharing CoRE Stack Explorer for QGIS

**CoRE Stack Explorer (`v0.4.2`)** has been submitted to the official [QGIS Plugins Portal (`https://plugins.qgis.org/plugins/corestack_qgis`)](https://plugins.qgis.org/plugins/corestack_qgis) (**pending initial moderator approval**), and is already immediately installable via a 1-click GitHub Release ZIP and a live auto-updating QGIS Plugin Repository XML.

---

## 1. Public Portal, Download & Auto-Updating Repository Links

- **Official QGIS Plugins Portal (Submitted — Pending Moderator Approval):**
  `https://plugins.qgis.org/plugins/corestack_qgis`
- **Direct 1-Click ZIP Download (Latest Release — Live Now):**
  `https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip`
- **Live Auto-Updating QGIS Plugin Repository XML URL (Live Now):**
  `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
- **Public Source & Release Page:**
  `https://github.com/amitportal/qgis-plugin-corestack`

While official QGIS Plugins Portal moderation is pending, anyone can paste the Repository XML URL into **QGIS → Plugins → Manage and Install Plugins… → Settings → Plugin Repositories → Add…** to browse, install, and automatically receive future updates right inside QGIS Plugin Manager.

---

## 2. Official QGIS Plugins Portal Status (`plugins.qgis.org`)

`qgis-corestack-0.4.2.zip` has already been uploaded to [`https://plugins.qgis.org/plugins/corestack_qgis`](https://plugins.qgis.org/plugins/corestack_qgis) (**pending moderator approval**) and passes every official portal compliance check (`corestack_qgis/` top-level folder, valid UTF-8 `metadata.txt`, `LICENSE`, `< 64 KB` `icon.png`, zero `__pycache__`, zero Bandit/Flake8/Qt6 issues, normalized `0644` permissions). Once a QGIS portal moderator approves the initial listing (typically 1–3 days), **CoRE Stack Explorer** will appear automatically in every QGIS user's default Plugin Manager without needing to add any custom repository URL.

For publishing future versions to `plugins.qgis.org`:

1. Sign in with your OSGeo ID at [https://plugins.qgis.org/plugins/corestack_qgis](https://plugins.qgis.org/plugins/corestack_qgis) (or [https://plugins.qgis.org/plugins/add/](https://plugins.qgis.org/plugins/add/)).
2. Click **Add version**, select the newly packaged `qgis-corestack-<version>.zip` (from the GitHub Release or `dist/`), and click **Upload**.

---

## 3. Releasing a New Version

1. Bump `version=` and `changelog=` in `corestack_qgis/metadata.txt`.
2. Run verification & rebuild:
   ```bash
   python3 -m unittest discover -s tests -v
   python3 scripts/package_plugin.py
   python3 scripts/build_qgis_repo_xml.py
   ```
3. Commit `metadata.txt` and `repo/plugins.xml`, then tag and push (`git tag -a v0.4.0 -m "v0.4.0" && git push origin main v0.4.0`). The `.github/workflows/release.yml` workflow automatically runs tests, packages the ZIP, and publishes the GitHub Release assets.
