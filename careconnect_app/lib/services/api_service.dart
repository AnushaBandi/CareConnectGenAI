import 'dart:convert';
import 'dart:io';
import 'package:firebase_auth/firebase_auth.dart';

class ApiService {
  static const String _wsBase = String.fromEnvironment(
    'CARECONNECT_WS_BASE',
    defaultValue: '',
  );

  static String get _httpBase {
    if (_wsBase.isEmpty) return '';
    final uri = Uri.parse(_wsBase);
    final scheme = uri.scheme == 'wss' ? 'https' : 'http';
    return Uri(scheme: scheme, host: uri.host, port: uri.hasPort ? uri.port : null).toString();
  }

  static Future<String?> _token() async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return null;
    return user.getIdToken(true);
  }

  static Future<Map<String, dynamic>> _get(String path) async {
    final token = await _token();
    final client = HttpClient();
    final req = await client.getUrl(Uri.parse('$_httpBase$path'));
    if (token != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    final resp = await req.close();
    final body = await utf8.decodeStream(resp);
    client.close();
    return jsonDecode(body) as Map<String, dynamic>;
  }

  static Future<Map<String, dynamic>> _post(String path, Map<String, dynamic> data) async {
    final token = await _token();
    final client = HttpClient();
    final req = await client.postUrl(Uri.parse('$_httpBase$path'));
    req.headers.set(HttpHeaders.contentTypeHeader, 'application/json');
    if (token != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    req.write(jsonEncode(data));
    final resp = await req.close();
    final body = await utf8.decodeStream(resp);
    client.close();
    return jsonDecode(body) as Map<String, dynamic>;
  }

  static Future<Map<String, dynamic>> _patch(String path, Map<String, dynamic> data) async {
    final token = await _token();
    final client = HttpClient();
    final req = await client.patchUrl(Uri.parse('$_httpBase$path'));
    req.headers.set(HttpHeaders.contentTypeHeader, 'application/json');
    if (token != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    req.write(jsonEncode(data));
    final resp = await req.close();
    final body = await utf8.decodeStream(resp);
    client.close();
    return jsonDecode(body) as Map<String, dynamic>;
  }

  static Future<void> _delete(String path) async {
    final token = await _token();
    final client = HttpClient();
    final req = await client.deleteUrl(Uri.parse('$_httpBase$path'));
    if (token != null) req.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
    final resp = await req.close();
    await resp.drain();
    client.close();
  }

  // ── Medicines ──────────────────────────────────────────────────────────────

  static Future<List<Map<String, dynamic>>> getMedicines() async {
    final result = await _get('/users/medicines');
    return List<Map<String, dynamic>>.from(result['medicines'] ?? []);
  }

  static Future<String> addMedicine(Map<String, dynamic> med) async {
    final result = await _post('/users/medicines', med);
    return result['id'] as String? ?? '';
  }

  static Future<void> deleteMedicine(String id) => _delete('/users/medicines/$id');

  // ── User Profile ───────────────────────────────────────────────────────────

  static Future<Map<String, dynamic>> getProfile() => _get('/users/profile');

  static Future<void> upsertProfile(Map<String, dynamic> profile) =>
      _post('/users/profile', profile);

  // ── Meeting Notes ──────────────────────────────────────────────────────────

  static Future<List<Map<String, dynamic>>> getMeetingNotes() async {
    final result = await _get('/users/meeting_notes');
    return List<Map<String, dynamic>>.from(result['notes'] ?? []);
  }

  static Future<String> createMeetingNote(Map<String, dynamic> note) async {
    final result = await _post('/users/meeting_notes', note);
    return result['id'] as String? ?? '';
  }

  static Future<void> updateMeetingNote(String id, Map<String, dynamic> note) =>
      _patch('/users/meeting_notes/$id', note);

  // ── Notes Summarize ────────────────────────────────────────────────────────

  static Future<Map<String, dynamic>> summarizeNote(
          String transcript, List<String> allergies) =>
      _post('/notes/summarize', {'transcript': transcript, 'allergies': allergies});
}
