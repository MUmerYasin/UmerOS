// License: GPL-3.0 (GNU General Public License Version 3)
// UmerOS Backup Subsystem UI Service

import 'dart:convert';
import 'dart:io';

class BackupSnapshot {
  final String id;
  final String timestamp;
  final String level;
  final String path;
  final String sysVersion;
  final String description;

  BackupSnapshot({
    required this.id,
    required this.timestamp,
    required this.level,
    required this.path,
    required this.sysVersion,
    required this.description,
  });

  factory BackupSnapshot.fromJson(Map<String, dynamic> json) {
    return BackupSnapshot(
      id: json['id'] ?? '',
      timestamp: json['timestamp'] ?? '',
      level: json['level'] ?? '',
      path: json['path'] ?? '',
      sysVersion: json['sys_version'] ?? '',
      description: json['description'] ?? '',
    );
  }
}

class BackupService {
  static const String _envPython =
      String.fromEnvironment('UMEROS_PYTHON', defaultValue: 'python');
  static const String _envRoot =
      String.fromEnvironment('UMEROS_ROOT', defaultValue: '');
  static const String _cliRelPath = 'backup/cli.py';

  /// Executable used to invoke `python -m backup.cli`.
  static String get pythonCmd => _envPython;

  /// Locate the UmerOS repository root directory dynamically instead of
  /// relying on a hardcoded relative `'UmerOS'` working directory.
  ///
  /// Resolution order:
  /// 1. Explicit [override] if provided.
  /// 2. `--dart-define=UMEROS_ROOT=...` compile-time override.
  /// 3. `UMEROS_ROOT` process environment variable.
  /// 4. Walk upward from [Directory.current] looking for `backup/cli.py`.
  /// 5. Fall back to `Directory.current.path`.
  static String resolveRoot({String? override, Directory? startDir}) {
    final candidates = <String>[
      if (override != null && override.trim().isNotEmpty) override.trim(),
      if (_envRoot.trim().isNotEmpty) _envRoot.trim(),
      if ((Platform.environment['UMEROS_ROOT'] ?? '').trim().isNotEmpty)
        Platform.environment['UMEROS_ROOT']!.trim(),
    ];
    for (final c in candidates) {
      return c;
    }

    Directory dir = (startDir ?? Directory.current).absolute;
    for (var i = 0; i < 8; i++) {
      final marker = File('${dir.path}${Platform.pathSeparator}$_cliRelPath');
      if (marker.existsSync()) {
        return dir.path;
      }
      final parent = dir.parent;
      if (parent.path == dir.path) break;
      dir = parent;
    }
    return (startDir ?? Directory.current).path;
  }

  static Future<List<BackupSnapshot>> listSnapshots({String? rootDir}) async {
    final result = await Process.run(
      pythonCmd,
      ['-m', 'backup.cli', '--list', '--json'],
      workingDirectory: resolveRoot(override: rootDir),
    );

    if (result.exitCode == 0) {
      final out = result.stdout.toString().trim();
      if (out.isEmpty) {
        return [];
      }
      try {
        final List<dynamic> decoded = jsonDecode(out);
        return decoded
            .map((e) => BackupSnapshot.fromJson(e as Map<String, dynamic>))
            .toList();
      } catch (e) {
        throw Exception('Failed to parse backup list: $e');
      }
    } else {
      throw Exception('Error listing snapshots: ${result.stderr}');
    }
  }

  static Future<void> createSnapshot({
    String description = 'UI Generated Snapshot',
    String level = 'O',
    String? parts,
    String? rootDir,
  }) async {
    final args = <String>[
      '-m',
      'backup.cli',
      '--create',
      '--comments',
      description,
      '--tags',
      level,
      '--json',
    ];

    if (parts != null && parts.isNotEmpty) {
      args.addAll(['--parts', parts]);
    }

    final result = await Process.run(
      pythonCmd,
      args,
      workingDirectory: resolveRoot(override: rootDir),
    );
    if (result.exitCode != 0) {
      throw Exception('Failed to create snapshot: ${result.stderr}');
    }
  }

  static Future<bool> restoreSnapshot(
    String id, {
    String? parts,
    String? rootDir,
  }) async {
    final args = <String>['-m', 'backup.cli', '--restore', id, '--json'];

    if (parts != null && parts.isNotEmpty) {
      args.addAll(['--parts', parts]);
    }

    final result = await Process.run(
      pythonCmd,
      args,
      workingDirectory: resolveRoot(override: rootDir),
    );
    if (result.exitCode == 0) {
      return true;
    } else {
      throw Exception('Restore failed: ${result.stderr}');
    }
  }

  static Future<void> factoryReset({String? rootDir}) async {
    final process = await Process.start(
      pythonCmd,
      ['-m', 'backup.cli', '--factory-reset'],
      workingDirectory: resolveRoot(override: rootDir),
    );

    process.stdin.writeln('I AGREE');

    final exitCode = await process.exitCode;
    if (exitCode != 0) {
      throw Exception('Factory reset failed.');
    }
  }
}
