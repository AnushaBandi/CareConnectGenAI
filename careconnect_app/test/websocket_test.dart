import 'dart:async';
import 'dart:convert';
import 'package:web_socket_channel/web_socket_channel.dart';

void main() async {
  print('=== WebSocket Connection Test ===');
  print('');
  
  // Test configuration
  const wsUrl = 'wss://careconnect-backend-914880672983.us-central1.run.app/ws/test_user/test_session?token=test';
  
  print('Step 1: Parsing URL...');
  final uri = Uri.parse(wsUrl);
  print('  ✓ Scheme: ${uri.scheme}');
  print('  ✓ Host: ${uri.host}');
  print('  ✓ Port: ${uri.port}');
  print('  ✓ Path: ${uri.path}');
  print('');
  
  print('Step 2: Attempting WebSocket connection...');
  print('  URL: $wsUrl');
  
  try {
    final channel = WebSocketChannel.connect(Uri.parse(wsUrl));
    print('  ✓ WebSocket channel created');
    
    print('');
    print('Step 3: Waiting for connection ready...');
    await channel.ready.timeout(
      const Duration(seconds: 10),
      onTimeout: () {
        print('  ✗ Connection timeout after 10 seconds');
        throw TimeoutException('Connection timeout');
      },
    );
    print('  ✓ Connection established');
    
    print('');
    print('Step 4: Listening for messages...');
    final subscription = channel.stream.listen(
      (message) {
        print('  ✓ Received message: $message');
      },
      onError: (error) {
        print('  ✗ Stream error: $error');
      },
      onDone: () {
        print('  ✓ Connection closed');
      },
    );
    
    print('');
    print('Step 5: Sending test message...');
    channel.sink.add(jsonEncode({'type': 'text', 'text': 'Hello'}));
    print('  ✓ Message sent');
    
    print('');
    print('Waiting 5 seconds for response...');
    await Future.delayed(const Duration(seconds: 5));
    
    print('');
    print('Step 6: Closing connection...');
    await subscription.cancel();
    await channel.sink.close();
    print('  ✓ Connection closed cleanly');
    
    print('');
    print('=== TEST PASSED ===');
    
  } catch (e, stackTrace) {
    print('  ✗ ERROR: $e');
    print('');
    print('Stack trace:');
    print(stackTrace);
    print('');
    print('=== TEST FAILED ===');
  }
}
