import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart'
    show defaultTargetPlatform, TargetPlatform;

class DefaultFirebaseOptions {
  static FirebaseOptions get currentPlatform {
    switch (defaultTargetPlatform) {
      case TargetPlatform.android:
        return const FirebaseOptions(
          apiKey: 'AIzaSyDQzkL--KF8CTNf6EUxg0wBMsxpRnY2iQM',
          appId: '1:706480217799:android:cc1f7c19a9e56073cbe8e2',
          messagingSenderId: '706480217799',
          projectId: 'careconnect-a42dc',
          storageBucket: 'careconnect-a42dc.firebasestorage.app',
        );
      case TargetPlatform.iOS:
      case TargetPlatform.macOS:
        return const FirebaseOptions(
          apiKey: 'AIzaSyDQzkL--KF8CTNf6EUxg0wBMsxpRnY2iQM',
          appId: '1:706480217799:android:cc1f7c19a9e56073cbe8e2',
          messagingSenderId: '706480217799',
          projectId: 'careconnect-a42dc',
          iosBundleId: 'com.example.careconnect_app',
          storageBucket: 'careconnect-a42dc.firebasestorage.app',
        );
      case TargetPlatform.windows:
      case TargetPlatform.linux:
      case TargetPlatform.fuchsia:
        return const FirebaseOptions(
          apiKey: 'AIzaSyDQzkL--KF8CTNf6EUxg0wBMsxpRnY2iQM',
          appId: '1:706480217799:android:cc1f7c19a9e56073cbe8e2',
          messagingSenderId: '706480217799',
          projectId: 'careconnect-a42dc',
        );
    }
  }
}
