/// Windows-like Start Menu Popup
library;

import 'package:material_ui/material_ui.dart';
import 'package:google_fonts/google_fonts.dart';
import '../core/app_registry.dart';

class StartMenu extends StatefulWidget {
  final VoidCallback onClose;
  final OpenAppFn onOpenApp;

  const StartMenu({super.key, required this.onClose, required this.onOpenApp});

  @override
  State<StartMenu> createState() => _StartMenuState();
}

class _StartMenuState extends State<StartMenu> {
  final TextEditingController _searchController = TextEditingController();
  final ScrollController _listController = ScrollController();
  String _search = '';

  @override
  void dispose() {
    _searchController.dispose();
    _listController.dispose();
    super.dispose();
  }

  void _openById(String id) {
    final app = AppRegistry.byId(id);
    if (app != null) {
      widget.onOpenApp(app);
      widget.onClose();
    }
  }

  void _showAllApps() {
    _searchController.clear();
    setState(() => _search = '');
    if (_listController.hasClients) {
      _listController.animateTo(
        0,
        duration: const Duration(milliseconds: 200),
        curve: Curves.easeOut,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final apps = AppRegistry.apps;
    final query = _search.trim().toLowerCase();
    final filtered = query.isEmpty
        ? apps
        : apps
            .where((a) =>
                a.title.toLowerCase().contains(query) ||
                a.description.toLowerCase().contains(query))
            .toList();

    return GestureDetector(
      onTap: widget.onClose,
      child: Container(
        color: Colors.black.withValues(alpha: 0.3),
        child: Align(
          alignment: Alignment.bottomLeft,
          child: GestureDetector(
            // Absorb taps inside the menu card so the backdrop does not close it.
            onTap: () {},
            child: Container(
              width: 420,
              height: 560,
              margin: const EdgeInsets.only(left: 8, bottom: 80),
              decoration: BoxDecoration(
                color: colorScheme.surface.withValues(alpha: 0.95),
                borderRadius: BorderRadius.circular(16),
                border: Border.all(color: colorScheme.outlineVariant.withValues(alpha: 0.3)),
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: 0.3),
                    blurRadius: 24,
                    spreadRadius: 2,
                  ),
                ],
              ),
              child: Material(
                type: MaterialType.transparency,
                borderRadius: BorderRadius.circular(16),
                clipBehavior: Clip.antiAlias,
                child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.all(12),
                    child: TextField(
                      controller: _searchController,
                      autofocus: true,
                      decoration: InputDecoration(
                        hintText: 'Search apps...',
                        prefixIcon: const Icon(Icons.search, size: 20),
                        suffixIcon: _search.isEmpty
                            ? null
                            : IconButton(
                                tooltip: 'Clear search',
                                icon: const Icon(Icons.close, size: 18),
                                onPressed: _showAllApps,
                              ),
                        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12)),
                        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                      ),
                      onChanged: (v) => setState(() => _search = v),
                    ),
                  ),
                  if (query.isEmpty) ...[
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 12),
                      child: Row(
                        children: [
                          Text(
                            'Pinned',
                            style: GoogleFonts.inter(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: colorScheme.onSurfaceVariant,
                            ),
                          ),
                          const Spacer(),
                          TextButton(
                            onPressed: _showAllApps,
                            child: const Text('All apps', style: TextStyle(fontSize: 11)),
                          ),
                        ],
                      ),
                    ),
                    SizedBox(
                      height: 120,
                      child: GridView.builder(
                        padding: const EdgeInsets.symmetric(horizontal: 12),
                        gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                          crossAxisCount: 5,
                          mainAxisSpacing: 8,
                          crossAxisSpacing: 8,
                          childAspectRatio: 0.85,
                        ),
                        itemCount: apps.length > 10 ? 10 : apps.length,
                        itemBuilder: (context, index) {
                          final app = apps[index];
                          return _StartMenuItem(
                            app: app,
                            onTap: () {
                              widget.onOpenApp(app);
                              widget.onClose();
                            },
                          );
                        },
                      ),
                    ),
                    const Divider(height: 1),
                  ],
                  Expanded(
                    child: ListView.builder(
                      controller: _listController,
                      itemCount: filtered.length,
                      itemBuilder: (context, index) {
                        final app = filtered[index];
                        return ListTile(
                          leading: Container(
                            width: 32,
                            height: 32,
                            decoration: BoxDecoration(
                              color: app.color.withValues(alpha: 0.18),
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Icon(app.icon, size: 18, color: app.color),
                          ),
                          title: Text(app.title, style: GoogleFonts.inter(fontSize: 13, fontWeight: FontWeight.w500)),
                          subtitle: Text(
                            app.description,
                            style: GoogleFonts.inter(fontSize: 10, color: colorScheme.onSurfaceVariant),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          onTap: () {
                            widget.onOpenApp(app);
                            widget.onClose();
                          },
                        );
                      },
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      border: Border(top: BorderSide(color: colorScheme.outlineVariant.withValues(alpha: 0.3))),
                    ),
                    child: Row(
                      children: [
                        CircleAvatar(
                          radius: 14,
                          backgroundColor: colorScheme.primary,
                          child: const Icon(Icons.person, size: 14, color: Colors.white),
                        ),
                        const SizedBox(width: 8),
                        Text('User', style: GoogleFonts.inter(fontSize: 12, fontWeight: FontWeight.w500)),
                        const Spacer(),
                        IconButton(
                          tooltip: 'Settings',
                          icon: const Icon(Icons.settings, size: 18),
                          onPressed: () => _openById('settings'),
                        ),
                        IconButton(
                          tooltip: 'Power & Performance',
                          icon: const Icon(Icons.power_settings_new, size: 18),
                          onPressed: () => _openById('power'),
                        ),
                      ],
                    ),
                  ),
                ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _StartMenuItem extends StatelessWidget {
  final AppDefinition app;
  final VoidCallback onTap;

  const _StartMenuItem({required this.app, required this.onTap});

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(8),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: app.color.withValues(alpha: 0.18),
              borderRadius: BorderRadius.circular(10),
            ),
            child: Icon(app.icon, size: 22, color: app.color),
          ),
          const SizedBox(height: 4),
          Text(
            app.title,
            style: GoogleFonts.inter(fontSize: 9, fontWeight: FontWeight.w500),
            textAlign: TextAlign.center,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
          ),
        ],
      ),
    );
  }
}
