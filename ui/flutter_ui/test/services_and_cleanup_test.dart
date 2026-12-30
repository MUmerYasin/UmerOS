import 'dart:convert';
import 'dart:io';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_ui/services/backup_service.dart';
import 'package:flutter_ui/src/core/app_registry.dart';
import 'package:flutter_ui/src/core/start_menu.dart';
import 'package:flutter_ui/src/services/ai_service.dart';
import 'package:flutter_ui/src/services/live_task_controller.dart';
import 'package:flutter_ui/src/services/quantum_service.dart';
import 'package:flutter_ui/src/widgets/live_view_capsule.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

void main() {
  group('AiService (package:http)', () {
    test('checkHealth and listProviders work with MockClient', () async {
      final client = MockClient((req) async {
        if (req.url.path == '/health') {
          return http.Response(jsonEncode({'status': 'ok'}), 200);
        }
        if (req.url.path == '/api/ai/providers') {
          return http.Response(
            jsonEncode([
              {
                'id': 'ollama',
                'name': 'Ollama',
                'kind': 'local',
                'available': true,
                'consent': true,
                'models': ['llama3.2'],
                'streaming': true,
              },
            ]),
            200,
          );
        }
        return http.Response('not found', 404);
      });

      final service = AiService(client: client, baseUrl: 'http://test.local');
      expect(await service.checkHealth(), isTrue);
      final providers = await service.listProviders();
      expect(providers, hasLength(1));
      expect(providers.first.id, 'ollama');
      service.dispose();
    });

    test('chatStream parses SSE deltas cleanly', () async {
      final client = MockClient.streaming((req, _) async {
        expect(req.url.path, '/api/ai/chat');
        final payload = [
          'data: {"delta":"Hi "}\n',
          'data: {"delta":"UmerOS"}\n',
          'data: [DONE]\n',
        ].join();
        return http.StreamedResponse(
          Stream.value(utf8.encode(payload)),
          200,
          headers: {'content-type': 'text/event-stream'},
        );
      });

      final service = AiService(client: client, baseUrl: 'http://test.local');
      final chunks = <String>[];
      final full = await service.chatStream(
        message: 'hello',
        onDelta: chunks.add,
      );
      expect(full, 'Hi UmerOS');
      expect(chunks, ['Hi ', 'UmerOS']);
      service.dispose();
    });
  });

  group('QuantumService (package:http)', () {
    test('getStatusResult returns live result and handles failure', () async {
      final okClient = MockClient((req) async {
        expect(req.url.path, '/api/status');
        return http.Response(
          jsonEncode({'status': 'ok', 'backends': ['numpy', 'statevector']}),
          200,
        );
      });
      final okService =
          QuantumService(client: okClient, baseUrl: 'http://test.local');
      final ok = await okService.getStatusResult();
      expect(ok.isLive, isTrue);
      expect(ok.data!.availableBackends, ['numpy', 'statevector']);
      okService.dispose();

      final failClient = MockClient((_) async => http.Response('boom', 500));
      final failService =
          QuantumService(client: failClient, baseUrl: 'http://test.local');
      final fail = await failService.getStatusResult();
      expect(fail.isFailure, isTrue);
      failService.dispose();
    });
  });

  group('BackupService.resolveRoot', () {
    test('prefers explicit override and discovers backup/cli.py upward', () {
      expect(BackupService.resolveRoot(override: r'C:\custom\root'),
          r'C:\custom\root');

      final temp = Directory.systemTemp.createTempSync('umeros_root_test_');
      try {
        final cli = File('${temp.path}${Platform.pathSeparator}backup'
            '${Platform.pathSeparator}cli.py')
          ..createSync(recursive: true);
        expect(cli.existsSync(), isTrue);

        final nested = Directory('${temp.path}${Platform.pathSeparator}ui'
            '${Platform.pathSeparator}flutter_ui')
          ..createSync(recursive: true);

        expect(BackupService.resolveRoot(startDir: nested), temp.path);
      } finally {
        temp.deleteSync(recursive: true);
      }
    });
  });

  group('LiveTaskController', () {
    test('tracks upsert, progress, cancel, and clearCompleted', () {
      final ctrl = LiveTaskController();
      var notifications = 0;
      ctrl.addListener(() => notifications++);

      ctrl.upsertTask(LiveTaskInfo(
        taskId: 't1',
        title: 'Backup',
        progress: 0.2,
      ));
      expect(ctrl.activeTasks, hasLength(1));

      ctrl.updateProgress('t1', 1.0, statusText: 'Done');
      expect(ctrl.activeTasks.first.isCompleted, isTrue);
      expect(ctrl.activeTasks.first.progress, 1.0);

      ctrl.clearCompleted();
      expect(ctrl.activeTasks, isEmpty);

      ctrl.upsertTask(LiveTaskInfo(taskId: 't2', title: 'Download'));
      ctrl.cancelTask('t2');
      expect(ctrl.activeTasks, isEmpty);
      expect(notifications, 5);
    });
  });

  group('StartMenu wired buttons', () {
    testWidgets('Settings and Power buttons open the right apps',
        (tester) async {
      final opened = <String>[];
      var closed = 0;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: StartMenu(
              onClose: () => closed++,
              onOpenApp: (AppDefinition app) => opened.add(app.id),
            ),
          ),
        ),
      );

      await tester.tap(find.byTooltip('Settings'));
      await tester.pump();
      expect(opened, ['settings']);
      expect(closed, 1);

      await tester.tap(find.byTooltip('Power & Performance'));
      await tester.pump();
      expect(opened, ['settings', 'power']);
      expect(closed, 2);
    });
  });
}
