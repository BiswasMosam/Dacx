import 'dart:async';

import 'package:dacx/deck.dart';
import 'package:dacx/link.dart';
import 'package:dacx/pacing.dart';
import 'package:dacx/screens/deck_screen.dart';
import 'package:dacx/screens/media_screen.dart';
import 'package:dacx/theme.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// A PC that hands out one deck and its icons.
class _DeckPc extends DeckLink {
  Map<String, dynamic> deck = {
    'rev': 'a',
    'slots': [
      {'id': 'chrome', 'kind': 'app', 'label': 'Chrome', 'icon': 'c1'},
      null,
      {'id': 'lock', 'kind': 'pc', 'action': 'lock', 'label': 'Lock'},
    ],
  };
  final asked = <String>[];

  @override
  Future<Map<String, dynamic>> send(String type, [Map<String, dynamic> args = const {}]) async {
    asked.add('$type.${args['action']}');
    if (args['action'] == 'icon') return {'png': 'iVBORw0KGgo='};
    return args['rev'] == deck['rev'] ? {'rev': deck['rev']} : deck;
  }
}

void main() {
  group('PcAddress.fromQr', () {
    test('reads the desktop QR', () {
      final pc = PcAddress.fromQr('dacx://192.168.1.11:9876?code=372231')!;
      expect(pc.host, '192.168.1.11');
      expect(pc.port, 9876);
      expect(pc.code, '372231');
    });

    test('defaults the port', () {
      expect(PcAddress.fromQr('dacx://10.0.0.5?code=123456')!.port, PcAddress.defaultPort);
    });

    test('rejects other QR codes', () {
      expect(PcAddress.fromQr('https://example.com'), isNull);
      expect(PcAddress.fromQr('dacx://10.0.0.5:9876?code=12'), isNull);
      expect(PcAddress.fromQr('dacx://10.0.0.5:9876'), isNull);
      expect(PcAddress.fromQr('not a url at all'), isNull);
    });
  });

  group('PcAddress.fromInput', () {
    test('plain address uses the default port', () {
      final pc = PcAddress.fromInput(' 192.168.1.11 ', '372 231')!;
      expect(pc.host, '192.168.1.11');
      expect(pc.port, 9876);
      expect(pc.code, '372231');
      expect(pc.label, '192.168.1.11');
    });

    test('address with a port', () {
      final pc = PcAddress.fromInput('192.168.1.11:9000', '372231')!;
      expect(pc.port, 9000);
      expect(pc.label, '192.168.1.11:9000');
    });

    test('bad input', () {
      expect(PcAddress.fromInput('', '372231'), isNull);
      expect(PcAddress.fromInput('192.168.1.11', '3722'), isNull);
      expect(PcAddress.fromInput('192.168.1.11:99999', '372231'), isNull);
      expect(PcAddress.fromInput('192.168.1.11:abc', '372231'), isNull);
    });
  });

  test('mediaAppName', () {
    expect(mediaAppName('Spotify.exe'), 'Spotify');
    expect(mediaAppName('Comet.KVLEPZXF4RUS5KNSB43WD467EI'), 'Comet');
    expect(mediaAppName('SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify'), 'SpotifyMusic');
    expect(mediaAppName('Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic'), 'ZuneMusic');
    expect(mediaAppName(r'C:\Program Files\VideoLAN\VLC\vlc.exe'), 'vlc');
    expect(mediaAppName('Chrome'), 'Chrome');
    expect(mediaAppName('308046B0AF4A39CB'), isNull);
    expect(mediaAppName(''), isNull);
    expect(mediaAppName(null), isNull);
  });

  test('deckGrid keeps keys near square and fills both ways', () {
    expect(deckGrid(const Size(774, 368)), (cols: 6, rows: 3)); // phone on its side
    expect(deckGrid(const Size(316, 826)), (cols: 3, rows: 8)); // phone upright
    expect(deckGrid(const Size(1204, 776)), (cols: 8, rows: 5)); // tablet on its side
    expect(deckGrid(const Size(300, 300)), (cols: 3, rows: 3));
  });

  test('fmtTime', () {
    expect(fmtTime(0), '0:00');
    expect(fmtTime(23000), '0:23');
    expect(fmtTime(71999), '1:11');
    expect(fmtTime(3600000), '60:00');
    expect(fmtTime(-5), '0:00');
  });

  test('LatestSender sends the first and the newest value, nothing in between', () async {
    final sent = <int>[];
    final gates = <Completer<void>>[];
    final s = LatestSender<int>((v) {
      sent.add(v);
      final c = Completer<void>();
      gates.add(c);
      return c.future;
    });

    s.push(1); // goes out at once
    s.push(2);
    s.push(3);
    s.push(4); // only this one waits
    await Future<void>.delayed(Duration.zero);
    expect(sent, [1]);

    gates.last.complete();
    await Future<void>.delayed(Duration.zero);
    expect(sent, [1, 4]);

    gates.last.complete();
    await Future<void>.delayed(Duration.zero);
    expect(sent, [1, 4]);
  });

  test('LatestSender keeps going after a failed send', () async {
    final sent = <int>[];
    final s = LatestSender<int>((v) async {
      sent.add(v);
      if (v == 1) throw DeckError('boom');
    });
    s.push(1);
    s.push(2);
    await Future<void>.delayed(const Duration(milliseconds: 10));
    expect(sent, [1, 2]);
  });

  test('a key a PC from before the orange calls violet is drawn orange', () {
    expect(Note.fill('violet'), Deck.brand);
    expect(Note.on('violet'), Note.ink);
    expect(Note.fill('plain'), isNull);
  });

  group('DeckStore', () {
    setUp(() => SharedPreferences.setMockInitialValues({}));

    test('keeps the deck and its icons for the next start', () async {
      final pc = _DeckPc();
      final store = DeckStore(pc);
      expect(await store.refresh(cols: 6, rows: 3), isTrue);
      expect(await store.fetchIcons(), isTrue);

      final next = DeckStore(pc);
      await next.load(); // the app opening, before the PC answers
      expect([for (final k in next.deck.slots) k?.label], ['Chrome', null, 'Lock']);
      expect(next.icons.keys, ['c1']);
    });

    test('an unchanged deck is not drawn again, and an icon is asked for once', () async {
      final pc = _DeckPc();
      final store = DeckStore(pc);
      await store.refresh(cols: 6, rows: 3);
      expect(await store.refresh(cols: 6, rows: 3), isFalse);
      await store.fetchIcons();
      await store.fetchIcons();
      expect(pc.asked.where((a) => a == 'deck.icon'), hasLength(1));
    });

    test('icons of keys taken off the deck are let go', () async {
      final pc = _DeckPc();
      final store = DeckStore(pc);
      await store.refresh(cols: 6, rows: 3);
      await store.fetchIcons();
      pc.deck = {
        'rev': 'b',
        'slots': [
          {'id': 'lock', 'kind': 'pc', 'action': 'lock', 'label': 'Lock'},
        ],
      };
      await store.refresh(cols: 6, rows: 3);
      expect(store.icons, isEmpty);
      final p = await SharedPreferences.getInstance();
      expect(p.getKeys().where((k) => k.startsWith('icon.')), isEmpty);
    });

    test('a key put back on the deck gets its icon again', () async {
      final pc = _DeckPc();
      final whole = pc.deck;
      final store = DeckStore(pc);
      await store.refresh(cols: 6, rows: 3);
      await store.fetchIcons();
      for (final rev in ['b', 'c']) {
        pc.deck = {'rev': '$rev-empty', 'slots': <Object?>[]};
        await store.refresh(cols: 6, rows: 3);
        pc.deck = {...whole, 'rev': rev};
        await store.refresh(cols: 6, rows: 3);
        await store.fetchIcons();
        expect(store.icons.keys, ['c1'], reason: 'put back at $rev');
      }
    });

    test('a key of a kind this phone does not know is still read', () {
      final k = KeySpec.fromJson({'id': 'x', 'kind': 'macro', 'label': 'Later'});
      expect(k?.kind, 'macro');
      expect(KeySpec.fromJson({'kind': 'app'}), isNull);
    });
  });
}
