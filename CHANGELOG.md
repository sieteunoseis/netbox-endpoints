# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.1] - 2026-12-03

### Changed
- **Import from Vocera** button on the Endpoints list only shows when an Endpoint Type has a Vocera manufacturer
- Removed the Import from Vocera icon from the sidebar menu (the list-page button replaces it)

## [0.4.0] - 2026-12-03

### Added
- **Import from Vocera** page (Endpoints menu button, `/plugins/endpoints/import/vocera/`): upload the Vocera Administration Console device export unchanged (headerless 10-column CSV; a header row is detected and skipped), pick the Site (and a fallback Endpoint Type) for new endpoints, preview with dry run, then create new endpoints and update existing ones matched by MAC
- Badge type auto-detected from the serial number (first letter + length, learned from Vocera badges already in NetBox, e.g. K/H/J→B3000n, E/F/G→B3000, S→V5000); unrecognised serials use the fallback type
- **Import from Vocera** button on the Endpoints list page
- Vocera status mapping: Active→Active; Spare/Unregistered→Staged; Lost/Pending RMA/Sent for Repair/Received for Repair→Offline; Retired/RMA'ed→Decommissioned; optional skip of Retired/RMA'ed
- Uses bulk create/update for large exports (12k+ rows); these writes are not recorded in the changelog

## [0.3.1] - 2026-12-02

### Fixed
- Endpoint Type detail page crashed on NetBox 4.7 (`Table.__init__() got an unexpected keyword argument 'user'`); table is now built without `user=` and configured from the request

### Changed
- `min_version` set to 4.7.6 (tested version)

## [0.3.0] - 2026-11-17

### Added
- `top_level_menu` setting (default `True`); set `False` to list this plugin's menu items under the shared "Plugins" menu instead of its own top-level sidebar menu

### Changed
- Plugin display name shortened to "Endpoints" (was "NetBox Endpoints") so it matches the sidebar menu label

## [0.2.0] - 2026-03-09

### Added
- Dashboard widget: Endpoints Summary showing endpoint counts
  - Configurable grouping: by status, connection type, or endpoint type
  - Color-coded badges with proper text contrast
  - HTMX async loading for non-blocking dashboard page loads
  - Top 10 display when grouped by endpoint type

### Fixed
- Removed unused imports (api/serializers.py, models.py, forms.py, urls.py)
- Added max_version and Issues URL to project metadata

## [0.1.0] - 2025-02-04

### Added
- Initial release
- EndpointType model for defining endpoint models (manufacturer + model)
- Endpoint model with:
  - MAC address (unique identifier)
  - Name, serial number, asset tag
  - Site and location
  - Primary IPv4/IPv6 (FK to IPAddress)
  - Connection type (wireless/wired)
  - SSID (wireless) or connected interface (wired)
  - Tenant, contact, platform
  - Status choices (active, offline, staged, decommissioned)
  - Tags and custom fields support
- List, detail, create, edit, delete views for both models
- Bulk import, edit, and delete support
- REST API endpoints
- Navigation menu with endpoints icon
- Dynamic URL registration for plugin tab integration
