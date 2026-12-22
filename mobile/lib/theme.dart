import 'package:flutter/material.dart';

/// Colours for the deck itself. The desktop app uses the same violet.
class Deck {
  static const bg = Color(0xFF060608);
  static const body = Color(0xFF0D0D11);
  // Flat fills only: dark gradients band into visible steps on screens.
  static const key = Color(0xFF17171C);
  static const knob = Color(0xFF1C1C22);
  static const violet = Color(0xFF7C3AED);
  static const slot = Color(0xFF0E0E11);
  static const lcd = Color(0xFF040405);
  static const text = Color(0xFFECECF1);
  static const muted = Color(0xFF7A7A86);
  static const faint = Color(0xFF3A3A44);
  static const accent = Color(0xFF8B5CF6);
  static const accentDeep = Color(0xFF6D28D9);
  static const ok = Color(0xFF34D399);
  static const warn = Color(0xFFF5A524);
  static const danger = Color(0xFFF43F5E);
}

/// The canvas look for the deck page (docs/standards: "The canvas look"):
/// a faint grid on near-black, sticky-note keys, a violet selection box.
class Note {
  static const canvas = Color(0xFF0A0A0B);
  static const grid = Color(0x0DFFFFFF);
  static const select = Deck.accent;
  static const ink = Color(0xFF111114); // text on a light note

  /// Flat sticky-note fills, by the name the PC keeps for each key.
  static const fills = <String, Color>{
    'violet': Color(0xFF8B5CF6),
    'yellow': Color(0xFFF2B630),
    'green': Color(0xFF6CCB86),
    'pink': Color(0xFFF07AB4),
    'blue': Color(0xFF6AA8F5),
    'orange': Color(0xFFF59446),
  };

  /// The key's fill, or null for a plain dark key.
  static Color? fill(String name) => fills[name];

  /// Text and icons on [name]: dark on light notes, light on violet and plain.
  static Color on(String name) => name == 'violet' || fills[name] == null ? Deck.text : ink;
}

/// Mono, for status, labels and key combinations.
TextStyle mono({Color color = Deck.muted, double size = 11, FontWeight weight = FontWeight.w400}) => TextStyle(
      fontFamily: 'JetBrainsMono',
      color: color,
      fontSize: size,
      fontWeight: weight,
      letterSpacing: size * 0.04,
      height: 1.15,
    );

/// Black and green, for everything Spotify.
class Sp {
  static const bg = Color(0xFF000000);
  static const surface = Color(0xFF121212);
  static const raised = Color(0xFF1F1F1F);
  static const green = Color(0xFF1ED760);
  static const greenDeep = Color(0xFF169C46);
  static const text = Color(0xFFFFFFFF);
  static const sub = Color(0xFFB3B3B3);
  static const dim = Color(0xFF535353);
}

ThemeData buildTheme() {
  final base = ThemeData(
    brightness: Brightness.dark,
    useMaterial3: true,
    colorScheme: ColorScheme.fromSeed(
      seedColor: Deck.accent,
      brightness: Brightness.dark,
      surface: Deck.bg,
    ),
    scaffoldBackgroundColor: Deck.bg,
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
  );
  return base.copyWith(
    textTheme: base.textTheme.apply(
      bodyColor: Deck.text,
      displayColor: Deck.text,
    ),
    textSelectionTheme: const TextSelectionThemeData(
      cursorColor: Deck.accent,
      selectionHandleColor: Deck.accent,
    ),
  );
}

/// Small caps label used across the deck: "MEDIA", "VOLUME".
TextStyle capsLabel({Color color = Deck.muted, double size = 11}) => TextStyle(
      color: color,
      fontSize: size,
      fontWeight: FontWeight.w700,
      letterSpacing: size * 0.16,
    );

String fmtTime(int ms) {
  final s = (ms / 1000).floor().clamp(0, 359999);
  final m = s ~/ 60;
  return '$m:${(s % 60).toString().padLeft(2, '0')}';
}
