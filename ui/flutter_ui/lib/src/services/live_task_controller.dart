/// UmerOS Live Task Controller
/// =============================
/// Shared state for [LiveViewCapsule] in the desktop top bar so any
/// app or service can surface real in-progress background tasks
/// (downloads, backups, cloud deployments, quantum jobs, etc.)
/// without hardcoding placeholder entries.
library;

import 'package:flutter/foundation.dart';

import '../widgets/live_view_capsule.dart';

class LiveTaskController extends ChangeNotifier {
  final List<LiveTaskInfo> _tasks = [];

  List<LiveTaskInfo> get activeTasks => List.unmodifiable(_tasks);
  bool get hasTasks => _tasks.isNotEmpty;

  void upsertTask(LiveTaskInfo task) {
    final idx = _tasks.indexWhere((t) => t.taskId == task.taskId);
    if (idx >= 0) {
      _tasks[idx] = task;
    } else {
      _tasks.add(task);
    }
    notifyListeners();
  }

  void updateProgress(
    String taskId,
    double progress, {
    String? statusText,
    bool? isCompleted,
  }) {
    final idx = _tasks.indexWhere((t) => t.taskId == taskId);
    if (idx < 0) return;
    final old = _tasks[idx];
    _tasks[idx] = LiveTaskInfo(
      taskId: old.taskId,
      title: old.title,
      icon: old.icon,
      progress: progress.clamp(0.0, 1.0),
      statusText: statusText ?? old.statusText,
      isCompleted: isCompleted ?? progress >= 1.0,
    );
    notifyListeners();
  }

  void cancelTask(String taskId) {
    final before = _tasks.length;
    _tasks.removeWhere((t) => t.taskId == taskId);
    if (_tasks.length != before) {
      notifyListeners();
    }
  }

  void clearCompleted() {
    final before = _tasks.length;
    _tasks.removeWhere((t) => t.isCompleted);
    if (_tasks.length != before) {
      notifyListeners();
    }
  }
}
