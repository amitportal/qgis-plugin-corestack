# Publishing & Sharing CoRE Stack Explorer for QGIS

**CoRE Stack Explorer** is already published publicly with a 1-click download link and a live auto-updating QGIS Plugin Repository XML, and is 100% compliant with the official [QGIS Plugins Portal (`plugins.qgis.org`)](https://plugins.qgis.org/).

---

## 1. Public Download & Auto-Updating Repository Links (Live Now)

- **Direct 1-Click ZIP Download (Latest Release):**
  `https://github.com/amitportal/qgis-plugin-corestack/releases/latest/download/qgis-corestack-0.4.2.zip`
- **Live Auto-Updating QGIS Plugin Repository XML URL:**
  `https://raw.githubusercontent.com/amitportal/qgis-plugin-corestack/main/repo/plugins.xml`
- **Public Source & Release Page:**
  `https://github.com/amitportal/qgis-plugin-corestack`

Anyone can paste the Repository XML URL into **QGIS → Plugins → Manage and Install Plugins… → Settings → Plugin Repositories → Add…** to browse, install, and automatically receive future updates right inside QGIS Plugin Manager.

---

## 2. Submitting to the Official QGIS Plugins Portal (`plugins.qgis.org`)

`plugins.qgis.org` requires interactive OSGeo account authentication in a browser (so it cannot be automated anonymously). The release ZIP (`qgis-corestack-0.4.2.zip`) already passes every official portal compliance check (`corestack_qgis/` top-level folder, valid UTF-8 `metadata.txt`, `LICENSE`, `< 64 KB` `icon.png`, zero `__pycache__`, zero Bandit/Flake8/Qt6 issues, normalized `0644` permissions):

1. Sign in with your OSGeo ID at [https://plugins.qgis.org/plugins/add/](https://plugins.qgis.org/plugins/add/) (create a free OSGeo User ID at [https://www.osgeo.org/community/getting-started-osgeo/osgeo_userid/](https://www.osgeo.org/community/getting-started-osgeo/osgeo_userid/) if needed).
2. Click **Choose File**, select `qgis-corestack-0.4.2.zip` (from the GitHub Release or `dist/`), and click **Upload**.
3. Once a QGIS portal moderator approves the initial listing (typically 1–3 days), **CoRE Stack Explorer** appears automatically in every QGIS user's default Plugin Manager without needing to add any custom repository URL.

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
