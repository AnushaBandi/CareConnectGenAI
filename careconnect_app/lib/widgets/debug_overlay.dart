import 'package:flutter/material.dart';

class DebugOverlay extends StatelessWidget {
  final String backendUrl;
  final String? userId;
  final bool isConnected;
  final String? lastError;

  const DebugOverlay({
    super.key,
    required this.backendUrl,
    this.userId,
    required this.isConnected,
    this.lastError,
  });

  @override
  Widget build(BuildContext context) {
    return Positioned(
      top: 100,
      left: 10,
      right: 10,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: Colors.black.withOpacity(0.8),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            const Text(
              '🔍 DEBUG INFO',
              style: TextStyle(
                color: Colors.white,
                fontWeight: FontWeight.bold,
                fontSize: 12,
              ),
            ),
            const SizedBox(height: 8),
            _buildRow('Backend URL', backendUrl.isEmpty ? '❌ NOT SET' : backendUrl),
            _buildRow('User ID', userId ?? '❌ NOT SET'),
            _buildRow('Connection', isConnected ? '✅ CONNECTED' : '❌ DISCONNECTED'),
            if (lastError != null) ...[
              const SizedBox(height: 4),
              Text(
                'Error: $lastError',
                style: const TextStyle(color: Colors.red, fontSize: 10),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildRow(String label, String value) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '$label: ',
            style: TextStyle(
              color: Colors.grey[400],
              fontSize: 10,
              fontWeight: FontWeight.bold,
            ),
          ),
          Expanded(
            child: Text(
              value,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 10,
              ),
              overflow: TextOverflow.ellipsis,
              maxLines: 2,
            ),
          ),
        ],
      ),
    );
  }
}
