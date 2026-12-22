import 'dart:convert';
import 'dart:typed_data';

import 'package:shared_preferences/shared_preferences.dart';

import 'link.dart';

/// One key as the PC describes it. The phone draws it and, when it is
/// pressed, sends back only [id]: never a path or a key combination.
class KeySpec {
  const KeySpec({
    required this.id,
    required this.kind,
    required this.label,
    this.color = 'plain',
    this.page,
    this.action,
    this.combo,
    this.icon,
    this.missing = false,
    this.reading,
    this.count,
  });

  final String id;

  /// page, app, pc, shortcut, brightness, live or steps.
  final String kind;
  final String label;

  /// A sticky-note colour name, or plain.
  final String color;
  final String? page; // media, spotify
  final String? action; // mute_mic, screenshot, lock, screen_off, sound_out
  final String? combo; // Ctrl+Shift+M, to show
  final String? icon; // the app icon's cache token
  final bool missing; // the app isn't where its key says
  final String? reading; // a live key's: gpu_temp, gpu_load, cpu, ram, clock
  final int? count; // a Steps key's number of steps; what they do stays on the PC

  /// Its face shows something the PC reads every two seconds: a live key's
  /// number, or the output a Sound output key is playing on.
  bool get isLive => kind == 'live' || (kind == 'pc' && action == 'sound_out');

  static KeySpec? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id'], kind = raw['kind'];
    if (id is! String || kind is! String) return null;
    String? s(String k) => raw[k] is String ? raw[k] as String : null;
    return KeySpec(
      id: id,
      kind: kind,
      label: s('label') ?? '',
      color: s('color') ?? 'plain',
      page: s('page'),
      action: s('action'),
      combo: s('combo'),
      icon: s('icon'),
      missing: raw['missing'] == true,
      reading: s('reading'),
      count: raw['count'] is int ? raw['count'] as int : null,
    );
  }
}

/// What a live key shows now: 56 °C, filled to 0.56. [level] is left out
/// where a bar means nothing (the clock, a sound output's name).
class LiveReading {
  const LiveReading(this.text, {this.unit, this.level});

  final String text;
  final String? unit;
  final double? level;

  static LiveReading? fromJson(Object? raw) {
    if (raw is! Map || raw['text'] is! String) return null;
    final level = raw['level'];
    return LiveReading(
      raw['text'] as String,
      unit: raw['unit'] is String ? raw['unit'] as String : null,
      level: level is num ? level.toDouble().clamp(0.0, 1.0) : null,
    );
  }

  /// Every reading in the PC's answer, by key id; null where it can't read one.
  static Map<String, LiveReading?> allFrom(Object? raw) => raw is Map
      ? {for (final e in raw.entries) if (e.key is String) e.key as String: fromJson(e.value)}
      : const {};
}

/// The deck: keys in reading order, null for an empty slot. The phone lays
/// them out in whatever grid fits its screen. A PC with app decks (Dacx 0.4)
/// sends the deck of the program in front, and names it.
class DeckLayout {
  const DeckLayout(this.rev, this.slots, {this.deckId = 'main', this.deckName = 'Main'});

  final String rev;
  final List<KeySpec?> slots;
  final String deckId;
  final String deckName;

  static const empty = DeckLayout('', []);

  static DeckLayout? fromJson(Object? raw) {
    if (raw is! Map || raw['rev'] is! String || raw['slots'] is! List) return null;
    final d = raw['deck'] is Map ? raw['deck'] as Map : const {};
    return DeckLayout(
      raw['rev'] as String,
      [for (final s in raw['slots'] as List) KeySpec.fromJson(s)],
      deckId: d['id'] is String ? d['id'] as String : 'main',
      deckName: d['name'] is String ? d['name'] as String : 'Main',
    );
  }

  bool get hasBrightness => slots.any((k) => k?.kind == 'brightness');
}

/// Keeps the deck the PC last sent, and its app icons, so the keys are drawn
/// the moment the app opens, before the PC has answered.
class DeckStore {
  DeckStore(this._link);

  final DeckLink _link;
  DeckLayout deck = DeckLayout.empty;
  final _raw = <String, Object?>{};
  final icons = <String, Uint8List>{};
  final _asked = <String>{};

  Future<void> load() async {
    final p = await SharedPreferences.getInstance();
    final saved = p.getString('deck');
    if (saved == null) return;
    try {
      final raw = jsonDecode(saved);
      deck = DeckLayout.fromJson(raw) ?? deck;
    } on FormatException {
      return;
    }
    for (final k in deck.slots) {
      final t = k?.icon;
      final b64 = t == null ? null : p.getString('icon.$t');
      if (t != null && b64 != null) icons[t] = base64Decode(b64);
    }
  }

  /// Asks the PC for the deck. True when it changed.
  Future<bool> refresh({required int cols, required int rows}) async {
    final r = await _link.send('deck', {'action': 'get', 'rev': deck.rev, 'cols': cols, 'rows': rows});
    if (r['slots'] == null) return false;
    final next = DeckLayout.fromJson(r);
    if (next == null) return false;
    final was = deck;
    deck = next;
    _raw
      ..clear()
      ..addAll({'rev': r['rev'], 'slots': r['slots'], if (r['deck'] != null) 'deck': r['deck']});
    final p = await SharedPreferences.getInstance();
    await p.setString('deck', jsonEncode(_raw));
    final keep = {for (final k in next.slots) ?k?.icon};
    // An edit: the icons of keys taken off this deck are let go, to be asked
    // for again if a key comes back. When the PC moves to another deck, the
    // icons of the one it left stay in memory, so they are there the moment it
    // returns. (Until 22 Dec 2026 they went without being asked for again, and
    // two visits to a game's deck left letters on the main one for good.)
    if (next.deckId == was.deckId) {
      for (final k in was.slots) {
        final t = k?.icon;
        if (t == null || keep.contains(t)) continue;
        icons.remove(t);
        _asked.remove(t);
      }
    }
    // The saved copy, for the next start, holds this deck's icons and no others.
    for (final k in p.getKeys().where((k) => k.startsWith('icon.'))) {
      if (!keep.contains(k.substring(5))) await p.remove(k);
    }
    for (final t in keep) {
      final png = icons[t];
      if (png != null && !p.containsKey('icon.$t')) await p.setString('icon.$t', base64Encode(png));
    }
    return true;
  }

  /// Fetches the icons this deck needs and doesn't have. True when one came.
  Future<bool> fetchIcons() async {
    var got = false;
    for (final k in deck.slots) {
      final t = k?.icon;
      if (k == null || t == null || icons.containsKey(t) || !_asked.add(t)) continue;
      final Map<String, dynamic> r;
      try {
        r = await _link.send('deck', {'action': 'icon', 'keyId': k.id});
      } catch (_) {
        _asked.remove(t);
        rethrow;
      }
      final b64 = r['png'];
      if (b64 is! String) {
        _asked.remove(t); // a Store app has one once it has been opened
        continue;
      }
      icons[t] = base64Decode(b64);
      final p = await SharedPreferences.getInstance();
      await p.setString('icon.$t', b64);
      got = true;
    }
    return got;
  }
}
