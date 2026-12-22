import 'dart:async';
import 'dart:math';

import 'package:dacx/link.dart';
import 'package:dacx/screens/deck_screen.dart';
import 'package:dacx/screens/media_screen.dart';
import 'package:dacx/screens/pair_screen.dart';
import 'package:dacx/screens/spotify_screen.dart';
import 'package:dacx/theme.dart';
import 'package:dacx/widgets/deck_key.dart';
import 'package:dacx/widgets/side_rail.dart';
import 'package:dacx/widgets/volume_knob.dart';
import 'package:flutter/material.dart';
import 'package:dacx/widgets/canvas.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Answers like the desktop app would, without a socket.
class FakeLink extends DeckLink {
  FakeLink({this.authorized = true, this.playing = true, this.livePc = true}) {
    pcName = 'Dexter';
  }

  final bool authorized;
  final bool playing;

  /// false: a PC from before live keys (0.3.0), which refuses the question.
  final bool livePc;
  int gpu = 56;
  bool stepFails = false;
  final calls = <String>[];
  final sent = <Map<String, dynamic>>[];

  /// The PC's starting deck, plus a shortcut and an app that isn't there.
  static final deck = {
    'rev': 'r1',
    'slots': [
      {'id': 'media', 'kind': 'page', 'page': 'media', 'label': 'Media', 'color': 'violet'},
      {'id': 'spotify', 'kind': 'page', 'page': 'spotify', 'label': 'Spotify', 'color': 'green'},
      {'id': 'chrome', 'kind': 'app', 'label': 'Chrome', 'color': 'plain', 'icon': 'c1', 'missing': false},
      {'id': 'gone', 'kind': 'app', 'label': 'Gone', 'color': 'yellow', 'icon': 'g1', 'missing': true},
      {'id': 'mic', 'kind': 'pc', 'action': 'mute_mic', 'label': 'Mute mic', 'color': 'plain'},
      null,
      {'id': 'meet', 'kind': 'shortcut', 'label': 'Ctrl+Shift+M', 'combo': 'Ctrl+Shift+M', 'color': 'pink'},
      {'id': 'bright', 'kind': 'brightness', 'label': 'Brightness', 'color': 'plain'},
      {'id': 'lock', 'kind': 'pc', 'action': 'lock', 'label': 'Lock', 'color': 'plain'},
      {'id': 'temp', 'kind': 'live', 'reading': 'gpu_temp', 'label': 'GPU temp', 'color': 'plain'},
      {'id': 'time', 'kind': 'live', 'reading': 'clock', 'label': 'Clock', 'color': 'yellow'},
      {'id': 'out', 'kind': 'pc', 'action': 'sound_out', 'label': 'Sound output', 'color': 'plain'},
      {'id': 'call', 'kind': 'steps', 'label': 'Start a call', 'color': 'pink', 'count': 4},
    ],
  };

  bool micMuted = false;

  /// An app's icon as the PC sends it, or null: a program with none to read.
  String? iconPng;

  /// While set, Spotify's answers wait for it: a slow or missing internet.
  Completer<void>? spotifyWaits;

  /// The deck this PC has now; a test swaps it to edit the deck on the PC.
  Map<String, Object> pcDeck = deck;

  LinkState linkState = LinkState.online;

  @override
  LinkState get state => linkState;

  @override
  Future<Map<String, dynamic>> send(String type, [Map<String, dynamic> args = const {}]) async {
    calls.add(type == 'press' ? 'press.${args['keyId']}' : '$type.${args['action']}');
    sent.add({'type': type, ...args});
    if (type == 'spotify' && spotifyWaits != null) await spotifyWaits!.future;
    if (type == 'press' && args['keyId'] == 'gone') {
      throw DeckError("Gone isn't at C:\\Gone.exe. Fix it in Dacx on your PC.");
    }
    if (type == 'press' && args['keyId'] == 'mic') return {'micMuted': micMuted = !micMuted};
    if (type == 'press' && args['keyId'] == 'call' && stepFails) {
      throw DeckError("Step 2 of 4: Zoom isn't at C:\\Zoom.exe. Fix it in Dacx on your PC.");
    }
    if (type == 'deck' && args['action'] == 'live') {
      if (!livePc) throw DeckError('Unknown deck action: live');
      return {
        'live': {
          'temp': {'text': '$gpu', 'unit': '°C', 'level': gpu / 100},
          'time': {'text': '9:41', 'unit': 'PM'},
          'out': {'text': 'Headphones'},
        },
      };
    }
    return switch ((type, args['action'])) {
      ('deck', 'get') => args['rev'] == pcDeck['rev'] ? {'rev': pcDeck['rev']} : pcDeck,
      ('deck', 'icon') => {'png': iconPng},
      ('brightness', 'get') => {'brightness': 70},
      ('media', 'state') => {
        'volume': 56,
        'muted': false,
        'session': {'app': 'Spotify.exe', 'title': 'Midnight City', 'artist': 'M83', 'playing': true},
      },
      ('spotify', 'status') => {
        'authorized': authorized,
        'spotify': playing
            ? {
                'connected': true,
                'playing': true,
                'trackId': 't1',
                'track': 'A Really Quite Long Song Title That Has To Wrap Or Clip Somewhere',
                'artist': 'Some Artist, Another Artist',
                'album': 'Album',
                'albumArt': null,
                'progress': 23000,
                'duration': 71000,
                'shuffle': true,
                'repeat': 'context',
                'volume': 64,
                'supportsVolume': true,
                'deviceId': 'd1',
                'deviceName': 'DEXTER',
                'deviceType': 'Computer',
              }
            : {'connected': true, 'playing': false},
      },
      ('spotify', 'queue') => {
        'current': {'name': 'Now', 'artist': 'A', 'image': null},
        'queue': [
          for (var i = 0; i < 12; i++) {'name': 'Queued song $i', 'artist': 'Artist $i', 'image': null},
        ],
      },
      ('spotify', 'devices') => {
        'devices': [
          {'id': 'd1', 'name': 'DEXTER', 'type': 'Computer', 'active': true},
          {'id': 'd2', 'name': 'Pixel 8', 'type': 'Smartphone', 'active': false},
        ],
      },
      _ => <String, dynamic>{},
    };
  }
}

/// A game's own deck: one key, and none of the main deck's.
const _hades = {
  'rev': 'r-hades',
  'deck': {'id': 'd1', 'name': 'Hades'},
  'slots': [
    {'id': 'dash', 'kind': 'shortcut', 'label': 'Dash', 'color': 'plain', 'combo': 'Space'},
  ],
};

/// The smallest PNG: one pixel.
const _dot =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

const sizes = {
  'phone portrait': Size(392, 850),
  'phone landscape': Size(850, 392),
  'small portrait': Size(360, 640),
  'small landscape': Size(640, 360),
  'tablet portrait': Size(800, 1280),
  'tablet landscape': Size(1280, 800),
};

Future<void> _show(WidgetTester tester, Size size, DeckLink link, Widget page) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    LinkScope(
      link: link,
      child: MaterialApp(theme: buildTheme(), home: page),
    ),
  );
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump(const Duration(milliseconds: 1200));
}

Future<void> _close(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 1));
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  for (final MapEntry(key: name, value: size) in sizes.entries) {
    group(name, () {
      testWidgets('deck fills the screen with near-square keys', (tester) async {
        await _show(tester, size, FakeLink(), const DeckScreen());
        final keys = find.byType(DeckKey);
        final n = keys.evaluate().length;
        expect(n, greaterThanOrEqualTo(12));
        var left = double.infinity, right = 0.0, bottom = 0.0;
        for (var i = 0; i < n; i++) {
          final r = tester.getRect(keys.at(i));
          expect(r.width / r.height, inInclusiveRange(0.7, 1.45), reason: 'key $i is $r');
          left = r.left < left ? r.left : left;
          right = r.right > right ? r.right : right;
          bottom = r.bottom > bottom ? r.bottom : bottom;
        }
        // Edge to edge, no rail (Mosam, 22 Dec): only the 12 dp margin each side.
        expect(find.byType(SideRail), findsNothing);
        expect(left, closeTo(12, 1));
        expect(right, closeTo(size.width - 12, 1));
        expect(bottom, closeTo(size.height - 12, 1));
        expect(find.text('MEDIA'), findsOneWidget);
        expect(find.text('SPOTIFY'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: out of reach says so, and the PC sheet is a hold away', (tester) async {
        final link = FakeLink()..linkState = LinkState.reconnecting;
        await _show(tester, size, link, const DeckScreen());
        await tester.pump(const Duration(seconds: 3));
        expect(find.text('RECONNECTING TO DEXTER'), findsOneWidget);
        await tester.tap(find.text('RECONNECTING TO DEXTER'));
        await tester.pumpAndSettle();
        expect(find.text('Unpair this PC'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: holding an empty slot opens the PC sheet', (tester) async {
        await _show(tester, size, FakeLink(), const DeckScreen());
        expect(find.textContaining('RECONNECTING'), findsNothing);
        final empty = find.byWidgetPredicate((w) => w is DeckKey && w.child == null && w.onTap == null);
        await tester.longPress(empty.last);
        await tester.pumpAndSettle();
        expect(find.text('PAIRED PC'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: keys come from the PC and a press sends only the id', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        for (final label in ['CHROME', 'MUTE MIC', 'SHORTCUT', 'BRIGHTNESS', 'LOCK']) {
          expect(find.text(label), findsOneWidget, reason: label);
        }
        expect(find.text('Ctrl+\nShift+\nM'), findsOneWidget);
        await tester.tap(find.text('CHROME'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(link.sent.last, {'type': 'press', 'keyId': 'chrome'});
        // The press shows as a selection box, then it goes.
        final box = find.ancestor(of: find.text('CHROME'), matching: find.byType(SelectionBox));
        expect(tester.widget<SelectionBox>(box).on, isTrue);
        await tester.pump(const Duration(seconds: 1));
        expect(tester.widget<SelectionBox>(box).on, isFalse);
        await _close(tester);
      });

      testWidgets('deck: a key that fails says why on a sticky note', (tester) async {
        await _show(tester, size, FakeLink(), const DeckScreen());
        await tester.tap(find.text('GONE'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.textContaining("Gone isn't at"), findsOneWidget);
        await tester.pump(const Duration(seconds: 5));
        expect(find.byType(StickyNote), findsNothing);
        await _close(tester);
      });

      testWidgets('deck: mute mic shows the mic is off', (tester) async {
        await _show(tester, size, FakeLink(), const DeckScreen());
        expect(find.byIcon(Icons.mic_off_rounded), findsNothing);
        await tester.tap(find.text('MUTE MIC'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.byIcon(Icons.mic_off_rounded), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: a tap on brightness dims, the next brings it back', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        final knob = find.byType(VolumeKnob);
        await tester.tapAt(tester.getCenter(knob));
        await tester.pump(const Duration(milliseconds: 100));
        await tester.tapAt(tester.getCenter(knob));
        await tester.pump(const Duration(milliseconds: 100));
        final sets = [
          for (final m in link.sent)
            if (m['type'] == 'brightness' && m['action'] == 'set') m['value'],
        ];
        expect(sets, [10, 70]);
        await _close(tester);
      });

      testWidgets('deck: live keys show what the PC reads, every two seconds', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        expect(find.text('56'), findsOneWidget);
        expect(find.text('°C'), findsOneWidget);
        expect(find.text('9:41'), findsOneWidget);
        expect(find.text('PM'), findsOneWidget);
        // The Sound output key says where the sound is going.
        expect(find.text('HEADPHONES'), findsOneWidget);
        expect(find.text('SOUND OUTPUT'), findsNothing);
        link.gpu = 88;
        await tester.pump(const Duration(seconds: 2));
        await tester.pump();
        expect(find.text('88'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: a live key added on the PC reads at once, not two seconds later', (tester) async {
        final link = FakeLink()..pcDeck = {'rev': 'r0', 'slots': (FakeLink.deck['slots'] as List).sublist(0, 9)};
        await _show(tester, size, link, const DeckScreen());
        expect(link.calls, isNot(contains('deck.live')));
        await tester.pump(const Duration(seconds: 3));
        link.pcDeck = FakeLink.deck; // the PC window added the live keys
        link.onDeckChanged?.call();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.text('56'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: when the PC moves to an app\'s deck, its keys and its name show', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        // An edit to the same deck: new keys, no name.
        link.pcDeck = {...FakeLink.deck, 'rev': 'r-edit'};
        link.onDeckChanged?.call();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.text('MAIN'), findsNothing);
        // The game came to the front on the PC.
        link.pcDeck = _hades;
        link.onDeckChanged?.call();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.text('HADES'), findsOneWidget);
        expect(find.text('DASH'), findsOneWidget);
        expect(find.text('MEDIA'), findsNothing);
        await tester.pump(const Duration(milliseconds: 2500));
        expect(find.text('HADES'), findsNothing);
        await _close(tester);
      });

      testWidgets('deck: app icons are back at once after a visit to a game\'s deck', (tester) async {
        // Found 22 Dec 2026: after the second visit the icons never came back,
        // until the phone's Dacx was started again.
        final link = FakeLink()..iconPng = _dot;
        await _show(tester, size, link, const DeckScreen());
        await tester.pump(const Duration(seconds: 1));
        expect(find.byType(Image), findsNWidgets(2));
        for (var visit = 1; visit <= 3; visit++) {
          link.pcDeck = _hades;
          link.onDeckChanged?.call();
          await tester.pump(const Duration(milliseconds: 300));
          expect(find.text('DASH'), findsOneWidget);
          expect(find.byType(Image), findsNothing);
          link.pcDeck = FakeLink.deck;
          link.onDeckChanged?.call();
          await tester.pump(const Duration(milliseconds: 100));
          expect(find.byType(Image), findsNWidgets(2), reason: 'after visit $visit');
        }
        // Each was sent once; the phone kept them, and has them for its next start.
        expect(link.calls.where((c) => c == 'deck.icon').length, 2);
        final kept = await SharedPreferences.getInstance();
        expect(kept.getKeys().where((k) => k.startsWith('icon.')), {'icon.c1', 'icon.g1'});
        await _close(tester);
      });

      testWidgets('deck: a slow Spotify answer holds up neither the deck nor its icons', (tester) async {
        final slow = Completer<void>();
        final link = FakeLink()
          ..iconPng = _dot
          ..spotifyWaits = slow;
        await _show(tester, size, link, const DeckScreen());
        expect(find.byType(Image), findsNWidgets(2));
        // The game comes to the front while Spotify still hasn't answered.
        link.pcDeck = _hades;
        link.onDeckChanged?.call();
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.text('DASH'), findsOneWidget);
        slow.complete();
        await tester.pump();
        await _close(tester);
      });

      testWidgets('deck: pressing Sound output shows the new output at once', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        final before = link.calls.where((c) => c == 'deck.live').length;
        await tester.tap(find.text('HEADPHONES'));
        await tester.pump(const Duration(milliseconds: 300));
        expect(link.calls, contains('press.out'));
        expect(link.calls.where((c) => c == 'deck.live').length, before + 1);
        await _close(tester);
      });

      testWidgets('deck: a Steps key presses by its id, and a step that fails says which', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const DeckScreen());
        expect(find.byIcon(Icons.format_list_numbered_rounded), findsOneWidget);
        await tester.tap(find.text('START A CALL'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(link.sent.last, {'type': 'press', 'keyId': 'call'});
        link.stepFails = true;
        await tester.tap(find.text('START A CALL'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.textContaining('Step 2 of 4'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('deck: a PC from before live keys is asked once, and the keys still draw', (tester) async {
        final link = FakeLink(livePc: false);
        await _show(tester, size, link, const DeckScreen());
        await tester.pump(const Duration(seconds: 7));
        expect(link.calls.where((c) => c == 'deck.live').length, 1);
        expect(find.text('GPU TEMP'), findsOneWidget);
        expect(find.text('··'), findsNWidgets(2));
        expect(find.text('SOUND OUTPUT'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('media page', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const MediaScreen());
        expect(find.byType(VolumeKnob), findsOneWidget);
        // Clean at rest: no number, no − / +.
        expect(find.text('56'), findsNothing);
        expect(find.text('+'), findsNothing);
        expect(find.text('Midnight City'), findsNothing); // part of a rich text span
        expect(find.textContaining('Midnight City', findRichText: true), findsOneWidget);
        await tester.tap(find.text('PAUSE'));
        await tester.pump(const Duration(milliseconds: 100));
        expect(link.calls, contains('media.pause'));
        await _close(tester);
      });

      testWidgets('knob: hold to see the level, turn to change it, tap to mute', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const MediaScreen());
        final knob = tester.getRect(find.byType(VolumeKnob));
        final c = knob.center;
        final reach = knob.shortestSide / 2 * 0.6;

        // Hold without moving: the level shows, nothing changes.
        final g = await tester.startGesture(c + Offset(0, -reach));
        await tester.pump(const Duration(milliseconds: 200)); // hold delay passes
        await tester.pump(const Duration(milliseconds: 300)); // fade-in runs
        expect(find.text('56'), findsOneWidget);
        expect(find.text('+'), findsOneWidget);

        // A quarter turn clockwise, top to right: louder.
        for (var deg = -90; deg <= 0; deg += 10) {
          final a = deg * 3.14159265 / 180;
          await g.moveTo(c + Offset(reach * cos(a), reach * sin(a)));
          await tester.pump(const Duration(milliseconds: 16));
        }
        expect(link.calls.where((c) => c == 'volume.set'), isNotEmpty);
        expect(find.text('89'), findsOneWidget); // 56 + 90° of 270°
        await g.up();
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 600));
        expect(find.text('89'), findsNothing); // clean again
        expect(link.calls, isNot(contains('volume.mute')));

        // A quick tap mutes.
        await tester.tapAt(c);
        await tester.pump(const Duration(milliseconds: 100));
        expect(link.calls, contains('volume.mute'));
        await _close(tester);
      });

      testWidgets('spotify page: player, queue, devices', (tester) async {
        final link = FakeLink();
        await _show(tester, size, link, const SpotifyScreen());
        expect(find.text('0:23'), findsOneWidget);
        expect(find.text('1:11'), findsOneWidget);

        await tester.tap(find.byIcon(Icons.queue_music_rounded));
        await tester.pump(const Duration(milliseconds: 600));
        expect(find.text('Queue'), findsOneWidget);
        expect(find.text('Queued song 0'), findsOneWidget);

        await tester.tap(find.byIcon(Icons.arrow_back_rounded).last);
        await tester.pump(const Duration(milliseconds: 600));
        await tester.tap(find.byIcon(Icons.devices_rounded));
        await tester.pump(const Duration(milliseconds: 600));
        expect(find.text('Pixel 8'), findsOneWidget);
        expect(find.text('Listening on'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('spotify page: nothing playing', (tester) async {
        await _show(tester, size, FakeLink(playing: false), const SpotifyScreen());
        expect(find.text('Nothing playing'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('spotify page: not linked on the PC', (tester) async {
        await _show(tester, size, FakeLink(authorized: false), const SpotifyScreen());
        expect(find.text('Link Spotify on your PC'), findsOneWidget);
        await _close(tester);
      });

      testWidgets('pair screen', (tester) async {
        await _show(tester, size, DeckLink(), const PairScreen());
        expect(find.text('SCAN QR'), findsOneWidget);
        expect(find.text('CONNECT'), findsOneWidget);
        await _close(tester);
      });
    });
  }
}
