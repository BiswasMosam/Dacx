import 'package:dacx/link.dart';
import 'package:dacx/screens/deck_screen.dart';
import 'package:dacx/screens/trackpad_screen.dart';
import 'package:dacx/theme.dart';
import 'package:dacx/widgets/deck_key.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// A PC with a Chrome deck (22 Dec 2026): it moves between its decks when the
/// phone asks, and keeps what it was sent.
class Pc extends DeckLink {
  Pc({this.onChrome = true, this.keys = 2});

  bool onChrome;
  final int keys;
  final sent = <Map<String, dynamic>>[];
  int _rev = 0;

  @override
  LinkState get state => LinkState.online;

  Map<String, dynamic> get _deck => onChrome
      ? {
          'rev': 'c$_rev',
          'deck': {'id': 'd1', 'name': 'Chrome'},
          'switch': {'id': 'main', 'name': 'Main'},
          'slots': [
            {'id': 'new', 'kind': 'shortcut', 'label': 'New tab', 'combo': 'Ctrl+T', 'glyph': 'add'},
            {'id': 'gh', 'kind': 'link', 'label': 'Github', 'icon': 'i1'},
            for (var i = 2; i < keys; i++) {'id': 'k$i', 'kind': 'pc', 'action': 'lock', 'label': 'L$i'},
          ],
        }
      : {
          'rev': 'm$_rev',
          'deck': {'id': 'main', 'name': 'Main'},
          'switch': {'id': 'd1', 'name': 'Chrome'},
          'slots': [
            {'id': 'app', 'kind': 'app', 'label': 'Notes', 'icon': 'a1'},
            {'id': 'trackpad', 'kind': 'page', 'page': 'trackpad', 'label': 'Pad'},
            {'id': 'lock', 'kind': 'pc', 'action': 'lock', 'label': 'Lock'},
          ],
        };

  Iterable<Map<String, dynamic>> of(String type) => sent.where((m) => m['type'] == type);

  @override
  Future<Map<String, dynamic>> send(String type, [Map<String, dynamic> args = const {}]) async {
    sent.add({'type': type, ...args});
    if (type == 'deck' && args['action'] == 'show') {
      onChrome = args['deck'] == 'd1';
      _rev++;
    }
    if (type == 'deck' && args['action'] == 'get') return _deck;
    return {};
  }
}

const sizes = {'landscape': Size(850, 392), 'portrait': Size(392, 850), 'small': Size(640, 360)};

Future<void> show(WidgetTester tester, Size size, Pc pc, Widget page) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(LinkScope(link: pc, child: MaterialApp(theme: buildTheme(), home: page)));
  await tester.pump(const Duration(milliseconds: 50));
  await tester.pump(const Duration(milliseconds: 2500)); // the deck's name note goes
}

Future<void> close(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 1));
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  for (final MapEntry(key: name, value: size) in sizes.entries) {
    group(name, () {
      testWidgets('an app deck has a Main key in the corner, and Main has the way back', (tester) async {
        final pc = Pc();
        await show(tester, size, pc, const DeckScreen());
        final key = find.ancestor(of: find.text('MAIN'), matching: find.byType(DeckKey));
        expect(tester.getRect(key).bottomRight, within(distance: 2.0, from: size.bottomRight(const Offset(-12, -12))));
        await tester.tap(key);
        await tester.pump(const Duration(milliseconds: 100));
        await tester.pump(const Duration(milliseconds: 100));
        expect(pc.sent, contains(equals({'type': 'deck', 'action': 'show', 'deck': 'main'})));
        expect(find.text('LOCK'), findsOneWidget);
        await tester.pump(const Duration(seconds: 3));
        await tester.tap(find.text('CHROME'));
        await tester.pump(const Duration(milliseconds: 100));
        await tester.pump(const Duration(milliseconds: 100));
        expect(find.text('NEW TAB'), findsOneWidget);
        await close(tester);
      });

      testWidgets('a full app deck still has its Main key', (tester) async {
        await show(tester, size, Pc(keys: 40), const DeckScreen());
        expect(find.text('MAIN'), findsOneWidget);
        await close(tester);
      });

      testWidgets('trackpad: moves, taps, scrolls, drags', (tester) async {
        final pc = Pc();
        await show(tester, size, pc, const TrackpadScreen());
        expect(tester.takeException(), isNull);
        final c = tester.getCenter(find.byType(TouchPad));

        await tester.tapAt(c);
        await tester.pump();
        expect(pc.sent.last, {'type': 'pointer', 'action': 'click', 'button': 'left'});

        // Two fingers, tapped.
        pc.sent.clear();
        var a = await tester.startGesture(c, pointer: 11);
        var b = await tester.startGesture(c + const Offset(60, 0), pointer: 12);
        await a.up();
        await b.up();
        await tester.pump();
        expect(pc.sent, [
          {'type': 'pointer', 'action': 'click', 'button': 'right'},
        ]);

        // One finger, moved right: the pointer goes right, further than the finger, and nothing clicks.
        pc.sent.clear();
        a = await tester.startGesture(c, pointer: 13);
        for (var i = 0; i < 10; i++) {
          await a.moveBy(const Offset(4, 0));
          await tester.pump(const Duration(milliseconds: 8));
        }
        await a.up();
        await tester.pump();
        expect(pc.sent.every((m) => m['action'] == 'move' && m['dy'] == 0), isTrue);
        expect(pc.sent.fold<int>(0, (n, m) => n + (m['dx'] as int)), inInclusiveRange(70, 110));

        // Two fingers down the pad: the page follows them (the wheel turns up), and the pointer stays.
        pc.sent.clear();
        a = await tester.startGesture(c, pointer: 14);
        b = await tester.startGesture(c + const Offset(60, 0), pointer: 15);
        for (var i = 0; i < 10; i++) {
          await a.moveBy(const Offset(0, 4));
          await b.moveBy(const Offset(0, 4));
          await tester.pump(const Duration(milliseconds: 8));
        }
        await a.up();
        await b.moveBy(const Offset(0, 9)); // the last finger to leave moves nothing
        await b.up();
        await tester.pump();
        expect(pc.sent.map((m) => m['action']).toSet(), {'scroll'});
        expect(pc.sent.fold<int>(0, (n, m) => n + (m['dy'] as int)), closeTo(120, 12));

        // Held still, then moved: a drag, let go with the finger.
        pc.sent.clear();
        a = await tester.startGesture(c, pointer: 16);
        await tester.pump(const Duration(milliseconds: 500));
        await a.moveBy(const Offset(30, 0));
        await tester.pump();
        await a.up();
        await tester.pump();
        expect([for (final m in pc.sent) m['action']], ['down', 'move', 'up']);
        await close(tester);
      });

      testWidgets('trackpad: a button stays down while it is held, and is let go on leaving', (tester) async {
        final pc = Pc();
        await show(tester, size, pc, const TrackpadScreen());
        final g = await tester.startGesture(tester.getCenter(find.text('LEFT')), pointer: 21);
        await tester.pump();
        expect(pc.sent.last, {'type': 'pointer', 'action': 'down', 'button': 'left'});
        await tester.pumpWidget(const SizedBox());
        expect(pc.sent.last, {'type': 'pointer', 'action': 'up', 'button': 'left'});
        await g.up();
        await close(tester);
      });
    });
  }

  testWidgets('Android back goes to the main deck before it leaves', (tester) async {
    final pc = Pc();
    await show(tester, sizes['landscape']!, pc, const DeckScreen());
    await tester.binding.handlePopRoute();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('LOCK'), findsOneWidget);
    expect((tester.widget(find.byWidgetPredicate((w) => w is PopScope)) as PopScope).canPop, isTrue);
    await close(tester);
  });

  testWidgets('an app closes on a double tap; the first tap never waits, other keys never double', (tester) async {
    final pc = Pc(onChrome: false);
    await show(tester, sizes['landscape']!, pc, const DeckScreen());
    pc.sent.clear();
    await tester.tap(find.text('NOTES'));
    expect(pc.of('press'), [
      {'type': 'press', 'keyId': 'app'},
    ]);
    await tester.tap(find.text('NOTES'));
    expect(pc.of('press').last, {'type': 'press', 'keyId': 'app', 'twice': true});
    // A third is a first again.
    await tester.tap(find.text('NOTES'));
    expect(pc.of('press').last, {'type': 'press', 'keyId': 'app'});
    await tester.tap(find.text('LOCK'));
    await tester.tap(find.text('LOCK'));
    expect(pc.of('press').last, {'type': 'press', 'keyId': 'lock'});
    // An app, another key, the app again: not a double tap.
    await tester.tap(find.text('NOTES'));
    expect(pc.of('press').last, {'type': 'press', 'keyId': 'app'});
    await tester.pump(const Duration(seconds: 1));
    await close(tester);
  });

  testWidgets('a second tap never lands on the deck the first one brought up', (tester) async {
    final pc = Pc(onChrome: false);
    await show(tester, sizes['landscape']!, pc, const DeckScreen());
    await tester.tap(find.text('NOTES'));
    pc.onChrome = true;
    pc.onDeckChanged?.call();
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('NOTES'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('NEW TAB'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await close(tester);
  });

  testWidgets('the Trackpad key opens the trackpad', (tester) async {
    await show(tester, sizes['landscape']!, Pc(onChrome: false), const DeckScreen());
    await tester.tap(find.text('PAD'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.byType(TrackpadScreen), findsOneWidget);
    await close(tester);
  });
}
