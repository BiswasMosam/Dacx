import 'dart:convert';
import 'dart:io';

import 'package:dacx/link.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// A stand-in for the desktop's WebSocket server, speaking the same protocol.
class FakePc {
  FakePc({this.keys = true, Set<String>? known}) : issued = known ?? {};

  /// false: a PC from before keys (Dacx 0.2.0), which takes the code every time.
  final bool keys;
  String code = '123456';

  /// Above 0, codes are refused as locked, as after five wrong ones.
  int lockedFor = 0;

  /// The keys it gave out and still knows.
  final Set<String> issued;
  final sockets = <WebSocket>[];
  final seen = <Map<String, dynamic>>[];
  final signIns = <Map<String, dynamic>>[];
  final origins = <String?>[];
  HttpServer? _http;

  int get port => _http!.port;

  Future<void> start({int port = 0}) async {
    _http = await HttpServer.bind(InternetAddress.loopbackIPv4, port);
    _http!.listen((req) async {
      origins.add(req.headers.value('origin'));
      final ws = await WebSocketTransformer.upgrade(req);
      sockets.add(ws);
      var authed = false;
      ws.listen((raw) {
        final m = jsonDecode(raw as String) as Map<String, dynamic>;
        if (!authed) {
          signIns.add(m);
          final reply = _signIn(m);
          ws.add(jsonEncode(reply));
          if (reply['type'] == 'auth_ok') {
            authed = true;
          } else {
            ws.close();
          }
          return;
        }
        seen.add(m);
        if (m['type'] == 'boom') {
          ws.add(jsonEncode({'type': 'error', 'message': 'Spotify is sulking', 'id': m['id']}));
        } else if (m['type'] == 'slow') {
          // Reply to the fast one first, so ids have to sort it out.
          Future.delayed(const Duration(milliseconds: 150),
              () => ws.add(jsonEncode({'type': 'result', 'echo': 'slow', 'id': m['id']})));
        } else {
          ws.add(jsonEncode({'type': 'result', 'echo': m['type'], 'id': m['id']}));
        }
      });
    });
  }

  /// The rules of desktop/dacx/ws_server.py, with nothing else in the way.
  Map<String, dynamic> _signIn(Map<String, dynamic> m) {
    const ok = {'type': 'auth_ok', 'clientId': 'c1', 'host': 'TestPC'};
    if (m['type'] != 'auth') return {'type': 'auth_fail', 'reason': 'wrong_code'};
    if (keys && m.containsKey('key')) {
      return issued.contains(m['key'])
          ? {...ok, 'v': 2}
          : {'type': 'auth_fail', 'reason': 'unknown_phone'};
    }
    if (keys && lockedFor > 0) {
      return {'type': 'auth_fail', 'reason': 'locked', 'retryAfter': lockedFor};
    }
    if (m['code'] != code) return {'type': 'auth_fail', 'reason': 'wrong_code'};
    if (!keys || (m['v'] as int? ?? 1) < 2) return ok;
    final key = 'key${issued.length + 1}-${'k' * 40}';
    issued.add(key);
    code = '${int.parse(code) + 1}'; // a code pairs one phone
    return {...ok, 'v': 2, 'key': key};
  }

  /// Drops every socket, like a WiFi blip.
  Future<void> dropAll() async {
    for (final s in sockets) {
      await s.close();
    }
    sockets.clear();
  }

  /// Forget on the PC: every key stops working and every link closes.
  Future<void> forgetAll() async {
    issued.clear();
    await dropAll();
  }

  Future<void> stop() async => _http?.close(force: true);
}

Future<void> until(bool Function() ok, {Duration within = const Duration(seconds: 6)}) async {
  final end = DateTime.now().add(within);
  while (!ok()) {
    if (DateTime.now().isAfter(end)) fail('timed out waiting');
    await Future<void>.delayed(const Duration(milliseconds: 20));
  }
}

void main() {
  late FakePc pc;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    pc = FakePc();
    await pc.start();
  });

  tearDown(() => pc.stop());

  PcAddress addr([String? code]) => PcAddress('127.0.0.1', pc.port, code ?? pc.code);

  Future<SharedPreferences> saved() => SharedPreferences.getInstance();

  /// The PC closes and opens again on the same port, keeping its phones.
  Future<void> restartPc() async {
    final port = pc.port;
    final keys = pc.keys;
    final known = {...pc.issued};
    await pc.stop();
    await pc.dropAll();
    pc = FakePc(keys: keys, known: known)..code = '654321';
    await pc.start(port: port);
  }

  test('wrong code is refused and nothing is saved', () async {
    final link = DeckLink();
    final err = await link.pair(addr('000000'));
    expect(err, contains("didn't match"));
    expect(link.state, LinkState.unpaired);
    expect((await saved()).getString('pc.host'), isNull);
    link.dispose();
  });

  test('nobody listening gives a reachability message', () async {
    final link = DeckLink();
    final err = await link.pair(const PcAddress('127.0.0.1', 1, '123456'));
    expect(err, contains("Couldn't reach"));
    expect(link.state, LinkState.unpaired);
    link.dispose();
  });

  test('pairs, saves the PC, and matches replies to requests by id', () async {
    final link = DeckLink();
    expect(await link.pair(addr()), isNull);
    expect(link.state, LinkState.online);
    expect(link.pcName, 'TestPC');
    expect((await saved()).getString('pc.host'), '127.0.0.1');

    final slow = link.send('slow');
    final fast = link.send('media', {'action': 'state'});
    expect((await fast)['echo'], 'media');
    expect((await slow)['echo'], 'slow');
    expect(pc.seen.last['action'], 'state');

    await expectLater(link.send('boom'), throwsA(isA<DeckError>().having((e) => e.message, 'message', 'Spotify is sulking')));
    link.dispose();
  });

  test('reconnects on its own after the socket drops', () async {
    final link = DeckLink();
    await link.pair(addr());
    await pc.dropAll();
    await until(() => link.state == LinkState.reconnecting);
    await until(() => link.online);
    expect((await link.send('media'))['echo'], 'media');
    link.dispose();
  });

  test('a tap during a reconnect waits for the link instead of failing', () async {
    final link = DeckLink();
    await link.pair(addr());
    final port = pc.port;
    final known = {...pc.issued};
    await pc.stop();
    await pc.dropAll();
    await until(() => link.state == LinkState.reconnecting);

    // The PC comes back a moment after the tap.
    final tap = link.send('media', {'action': 'play'});
    await Future<void>.delayed(const Duration(milliseconds: 300));
    pc = FakePc(known: known);
    await pc.start(port: port);
    expect((await tap)['echo'], 'media');
    link.dispose();
  });

  test('restore() reconnects to the saved PC', () async {
    final first = DeckLink();
    await first.pair(addr());
    first.dispose();

    final link = DeckLink();
    await link.restore();
    expect(link.state, isNot(LinkState.unpaired));
    await until(() => link.online);
    expect(link.pcName, 'TestPC');
    link.dispose();
  });

  // ── Pair once, for good (Dacx 0.3.0) ──────────────────────────────────────
  // Until then the phone kept the code, and the PC made a new one at every
  // start, so the phone was sent back to pairing every morning (F4, 18 Dec).

  test('pairing keeps the key the PC gave, never the code', () async {
    final link = DeckLink();
    expect(await link.pair(addr()), isNull);
    expect(pc.signIns.single, {'type': 'auth', 'code': '123456', 'name': 'Dacx Mobile', 'v': 2});
    final prefs = await saved();
    expect(prefs.getString('pc.key'), pc.issued.single);
    expect(prefs.getString('pc.code'), isNull);
    link.dispose();
  });

  test('a restarted PC with a new code still lets the phone in', () async {
    final first = DeckLink();
    await first.pair(addr());
    first.dispose();

    await restartPc();
    final link = DeckLink();
    await link.restore();
    await until(() => link.online);
    expect(pc.signIns.single['key'], (await saved()).getString('pc.key'));
    expect(pc.signIns.single.containsKey('code'), isFalse);
    expect((await link.send('media'))['echo'], 'media');
    link.dispose();
  });

  test('a phone the PC forgot goes back to pairing and says why', () async {
    final link = DeckLink();
    await link.pair(addr());
    await pc.forgetAll();
    await until(() => link.state == LinkState.unpaired);
    expect(link.notice, 'TestPC forgot this phone. Scan its code to pair again.');
    expect(link.lastAddress, '127.0.0.1:${pc.port}');
    expect((await saved()).getString('pc.key'), isNull);
    link.dispose();
  });

  test('after too many wrong codes it says how long to wait', () async {
    final link = DeckLink();
    pc.lockedFor = 30;
    expect(await link.pair(addr()),
        'Too many wrong codes. Try again in 30 seconds, with the new code on your PC.');
    pc.lockedFor = 900;
    expect(await link.pair(addr()), contains('15 minutes'));
    expect(link.state, LinkState.unpaired);
    link.dispose();
  });

  test('a phone saved by 0.2.0 swaps its code for a key, then survives restarts', () async {
    SharedPreferences.setMockInitialValues({
      'pc.host': '127.0.0.1', 'pc.port': pc.port, 'pc.code': '123456',
      'pc.name': 'TestPC', 'pc.last': '127.0.0.1:${pc.port}',
    });
    final first = DeckLink();
    await first.restore();
    await until(() => first.online);
    final prefs = await saved();
    expect(prefs.getString('pc.key'), pc.issued.single);
    expect(prefs.getString('pc.code'), isNull);
    first.dispose();

    await restartPc();
    final link = DeckLink();
    await link.restore();
    await until(() => link.online);
    link.dispose();
  });

  test('the phone sends no Origin header, which the PC would refuse', () async {
    final link = DeckLink();
    await link.pair(addr());
    expect(pc.origins, [null]);
    link.dispose();
  });

  // ── A PC from before keys (Dacx 0.2.0) ────────────────────────────────────

  group('an older PC', () {
    setUp(() async {
      await pc.stop();
      pc = FakePc(keys: false);
      await pc.start();
    });

    test('pairs and reconnects with the code', () async {
      final first = DeckLink();
      expect(await first.pair(addr()), isNull);
      expect((await saved()).getString('pc.code'), '123456');
      expect((await saved()).getString('pc.key'), isNull);
      first.dispose();

      final link = DeckLink();
      await link.restore();
      await until(() => link.online);
      link.dispose();
    });

    test('with a new code sends the phone back to pairing, address kept', () async {
      final first = DeckLink();
      await first.pair(addr());
      first.dispose();

      pc.code = '654321'; // the desktop restarted
      final link = DeckLink();
      await link.restore();
      await until(() => link.state == LinkState.unpaired);
      expect(link.notice, 'TestPC has a new pairing code. Scan it again.');
      expect(link.lastAddress, '127.0.0.1:${pc.port}');
      expect((await saved()).getString('pc.code'), isNull);
      link.dispose();
    });
  });

  test('wait times read as words', () {
    expect(waitText(1), 'a second');
    expect(waitText(30), '30 seconds');
    expect(waitText(60), 'a minute');
    expect(waitText(120), '2 minutes');
    expect(waitText(900), '15 minutes');
  });
}
