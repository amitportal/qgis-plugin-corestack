# Publishing & Sharing CoRE Stack Explorer for QGIS

**CoRE Stack Explorer (`v0.4.2`)** is available on the official [QGIS Plugins Portal (`https://plugins.qgis.org/plugins/corestack_qgis`)](https://plugins.qgis.org/plugins/corestack_qgis) (installable directly from QGIS Plugin Manager by searching for **CoRE Stack Explorer**), and is also available via the GitHub Release ZIP and auto-updating QGIS Plugin Repository XML.

---

## 1. Public Portal, Download & Auto-Updating Repository Links

- **Official QGIS Plugins Portal:**
  `https://plugins.qgis.org/plugins/corestack_qgis`
- **Direct 1-Click ZIP Download (Latest Release):**
  `https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip`
- **Auto-Updating QGIS Plugin Repository XML URL (Optional):**
  `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
- **Public Source & Release Page:**
  `https://github.com/amitportal/qgis-plugin-corestack`

Users can install **CoRE Stack Explorer** directly via **QGIS → Plugins → Manage and Install Plugins… → All**, download the release ZIP, or optionally add the custom Repository XML URL under **Settings → Plugin Repositories → Add…**.

---

## 2. Official QGIS Plugins Portal Status (`plugins.qgis.org`)

`qgis-corestack-0.4.2.zip` is published at [`https://plugins.qgis.org/plugins/corestack_qgis`](https://plugins.qgis.org/plugins/corestack_qgis) and passes every official portal compliance check (`corestack_qgis/` top-level folder, valid UTF-8 `metadata.txt`, `LICENSE`, `< 64 KB` `icon.png`, zero `__pycache__`, zero Bandit/Flake8/Qt6 issues, normalized `0644` permissions). **CoRE Stack Explorer** can be installed directly from QGIS's default Plugin Manager without adding any custom repository URL.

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
