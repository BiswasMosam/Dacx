import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:flutter/widgets.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/io.dart';

/// unpaired: no PC saved, the pair screen shows.
/// connecting: first handshake with a PC the user just picked.
/// online: paired and talking.
/// reconnecting: paired, but the socket dropped; retrying in the background.
enum LinkState { unpaired, connecting, online, reconnecting }

class DeckError implements Exception {
  DeckError(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Where a PC lives. Comes from the desktop's QR code or is typed in.
class PcAddress {
  const PcAddress(this.host, this.port, this.code);
  final String host;
  final int port;
  final String code;

  static const defaultPort = 9876;
  static final _code = RegExp(r'^\d{6}$');

  /// The desktop's QR: dacx://192.168.1.11:9876?code=372231
  static PcAddress? fromQr(String raw) {
    final uri = Uri.tryParse(raw.trim());
    if (uri == null || uri.scheme != 'dacx' || uri.host.isEmpty) return null;
    final code = uri.queryParameters['code'] ?? '';
    if (!_code.hasMatch(code)) return null;
    return PcAddress(uri.host, uri.hasPort ? uri.port : defaultPort, code);
  }

  /// "192.168.1.11" or "192.168.1.11:9876", plus the 6-digit code.
  static PcAddress? fromInput(String address, String code) {
    final a = address.trim();
    final c = code.replaceAll(' ', '');
    if (a.isEmpty || !_code.hasMatch(c)) return null;
    final colon = a.lastIndexOf(':');
    if (colon == -1) return PcAddress(a, defaultPort, c);
    final port = int.tryParse(a.substring(colon + 1));
    if (port == null || port <= 0 || port > 65535) return null;
    return PcAddress(a.substring(0, colon), port, c);
  }

  String get label => port == defaultPort ? host : '$host:$port';
}

enum _Open { ok, wrongCode, locked, unknownPhone, unreachable, cancelled }

/// What this app speaks. 2: pair with the code once, then sign in with the
/// key the PC gives back. A PC from before keys ignores it and keeps using
/// the code (docs/protocol.md).
const protocolVersion = 2;

/// "30 seconds", "a minute", "15 minutes".
String waitText(int seconds) {
  if (seconds <= 1) return 'a second';
  if (seconds < 60) return '$seconds seconds';
  final minutes = (seconds / 60).ceil();
  return minutes == 1 ? 'a minute' : '$minutes minutes';
}

/// Where to ask for the PC: the whole network, and each of this phone's own
/// networks by its broadcast address. dart:io gives no netmask, so a /24 is
/// assumed, which is what home routers hand out.
Future<List<InternetAddress>> broadcastTargets() async {
  final out = <String>{'255.255.255.255'};
  try {
    for (final nic in await NetworkInterface.list(type: InternetAddressType.IPv4)) {
      for (final a in nic.addresses) {
        if (a.isLoopback || a.isLinkLocal) continue;
        final b = a.rawAddress;
        out.add('${b[0]}.${b[1]}.${b[2]}.255');
      }
    }
  } catch (_) {
    // The whole network still hears the question.
  }
  return [for (final a in out) InternetAddress(a)];
}

/// How long to wait for the PC to say where it is.
const findWithin = Duration(milliseconds: 1500);

/// The one WebSocket to the Dacx desktop app: pairing, request/reply, and
/// reconnecting quietly when the WiFi blinks. When the saved address stops
/// answering, it asks the network where the PC went (docs/protocol.md).
class DeckLink extends ChangeNotifier {
  /// [findAt] says where the question goes. Tests point it at loopback, so
  /// no test asks the real network.
  DeckLink({Future<List<InternetAddress>> Function()? findAt})
      : _findAt = findAt ?? broadcastTargets;

  final Future<List<InternetAddress>> Function() _findAt;

  LinkState _state = LinkState.unpaired;
  LinkState get state => _state;
  bool get online => state == LinkState.online;

  PcAddress? _pc;
  PcAddress? get pc => _pc;

  /// The PC's hostname, sent back when pairing succeeds.
  String? pcName;

  /// Last address typed or scanned, to prefill the pair screen.
  String? lastAddress;

  /// Shown on the pair screen after the PC stopped letting this phone in.
  String? notice;

  /// This phone's key for the paired PC. Null before pairing, and with a PC
  /// from before keys, which is signed in to with the code every time.
  String? _key;

  /// Seconds the PC said to wait, after too many wrong codes.
  int _lockedFor = 0;

  /// The paired PC's id. Only an answer that carries it can move the phone to
  /// a new address. Null with a PC from before Dacx 0.3.0, which is never
  /// searched for.
  String? _pcId;

  IOWebSocketChannel? _ch;
  StreamSubscription? _sub;
  Completer<Map<String, dynamic>>? _auth;
  final _pending = <int, Completer<Map<String, dynamic>>>{};

  /// The deck was edited in the PC window: ask for it now, not at the next poll.
  VoidCallback? onDeckChanged;
  int _nextId = 1;
  int _session = 0;
  int _attempt = 0;
  bool _dialing = false;
  Timer? _retry;

  void _set(LinkState s) {
    if (_state == s) return;
    _state = s;
    notifyListeners();
  }

  // ── Saved PC ──────────────────────────────────────────────────────────────

  Future<void> restore() async {
    final p = await SharedPreferences.getInstance();
    lastAddress = p.getString('pc.last');
    final host = p.getString('pc.host');
    final key = p.getString('pc.key');
    // Dacx Mobile 0.2.0 saved the code. It is tried once more, and a PC
    // with keys swaps it for one.
    final code = p.getString('pc.code');
    if (host == null || (key == null && code == null)) return;
    _key = key;
    _pcId = p.getString('pc.id');
    _pc = PcAddress(host, p.getInt('pc.port') ?? PcAddress.defaultPort, code ?? '');
    pcName = p.getString('pc.name');
    _set(LinkState.reconnecting);
    unawaited(_dial());
  }

  Future<void> _save() async {
    final pc = _pc;
    if (pc == null) return;
    final key = _key;
    final name = pcName ?? pc.host;
    final p = await SharedPreferences.getInstance();
    await p.setString('pc.host', pc.host);
    await p.setInt('pc.port', pc.port);
    if (key != null) {
      // The code was good for this one pairing; the key is what signs in now.
      await p.setString('pc.key', key);
      await p.remove('pc.code');
    } else {
      await p.setString('pc.code', pc.code);
    }
    final id = _pcId;
    if (id != null) await p.setString('pc.id', id);
    await p.setString('pc.name', name);
    await p.setString('pc.last', pc.label);
  }

  Future<void> _clearSaved() async {
    final p = await SharedPreferences.getInstance();
    for (final k in ['pc.host', 'pc.port', 'pc.key', 'pc.code', 'pc.id', 'pc.name']) {
      await p.remove(k);
    }
  }

  // ── Pairing ───────────────────────────────────────────────────────────────

  /// Pairs with [pc]. Returns null on success, or a message to show.
  Future<String?> pair(PcAddress pc) async {
    _teardown();
    _pc = pc;
    _key = null;
    _pcId = null;
    lastAddress = pc.label;
    notice = null;
    _set(LinkState.connecting);
    final r = await _open();
    if (r == _Open.ok) {
      await _save();
      return null;
    }
    _pc = null;
    _set(LinkState.unpaired);
    return switch (r) {
      _Open.wrongCode => "That code didn't match. Check the code on your PC.",
      _Open.locked => 'Too many wrong codes. Try again in ${waitText(_lockedFor)}, '
          'with the new code on your PC.',
      _ => "Couldn't reach ${pc.label}. Is Dacx open on your PC, "
          'and are both on the same WiFi?',
    };
  }

  Future<void> unpair() async {
    _teardown();
    _pc = null;
    _key = null;
    _pcId = null;
    pcName = null;
    await _clearSaved();
    _set(LinkState.unpaired);
  }

  /// Called when the app comes back to the foreground.
  void wake() {
    if (_state == LinkState.reconnecting) {
      _attempt = 0;
      unawaited(_dial());
    }
  }

  // ── Socket ────────────────────────────────────────────────────────────────

  Future<_Open> _open() async {
    final session = ++_session;
    final pc = _pc!;
    try {
      final ch = IOWebSocketChannel.connect(
        Uri(scheme: 'ws', host: pc.host, port: pc.port),
        connectTimeout: const Duration(seconds: 5),
        // A dead WiFi link otherwise goes unnoticed until the next tap. Not
        // shorter: busy WiFi can hold a pong back for a few seconds.
        pingInterval: const Duration(seconds: 10),
      );
      await ch.ready;
      if (session != _session) {
        unawaited(ch.sink.close());
        return _Open.cancelled;
      }
      _ch = ch;
      final auth = _auth = Completer<Map<String, dynamic>>();
      _sub = ch.stream.listen(
        (d) => _onData(session, d),
        onDone: () => _onClosed(session),
        onError: (_) => _onClosed(session),
      );
      final key = _key;
      ch.sink.add(jsonEncode({
        'type': 'auth',
        if (key != null) 'key': key else 'code': pc.code,
        'name': 'Dacx Mobile',
        'v': protocolVersion,
      }));

      final reply = await auth.future.timeout(const Duration(seconds: 5));
      if (session != _session) return _Open.cancelled;
      if (reply['type'] != 'auth_ok') {
        _closeSocket();
        // Turned away with its key: forgotten on the PC, or the PC lost its
        // list of phones. Only the code on its screen can pair it again.
        if (key != null) return _Open.unknownPhone;
        if (reply['reason'] == 'locked') {
          _lockedFor = (reply['retryAfter'] as num?)?.toInt() ?? 30;
          return _Open.locked;
        }
        return _Open.wrongCode;
      }
      final host = reply['host'] as String? ?? '';
      pcName = host.isEmpty ? pc.host : host;
      final newKey = reply['key'];
      final hasNewKey = newKey is String && newKey.isNotEmpty;
      if (hasNewKey) _key = newKey;
      // A phone paired before the PC gave ids learns it at its next sign-in.
      final id = reply['pc'];
      final hasNewId = id is String && id.isNotEmpty && id != _pcId;
      if (hasNewId) _pcId = id;
      if (hasNewKey || hasNewId) {
        await _save();
        if (session != _session) return _Open.cancelled;
      }
      _attempt = 0;
      _set(LinkState.online);
      return _Open.ok;
    } catch (_) {
      if (session != _session) return _Open.cancelled;
      _closeSocket();
      return _Open.unreachable;
    }
  }

  Future<void> _dial() async {
    _retry?.cancel();
    if (_pc == null || _dialing) return;
    _dialing = true;
    _Open r;
    try {
      r = await _open();
      if (r == _Open.unreachable) r = await _lookAround();
    } finally {
      _dialing = false;
    }
    if (r == _Open.ok || r == _Open.cancelled) return;
    if (r != _Open.unreachable) {
      final name = pcName ?? 'Your PC';
      notice = r == _Open.unknownPhone
          ? '$name forgot this phone. Scan its code to pair again.'
          // Signed in with a saved code (0.2.0, or a PC from before keys).
          // Its code changes at each start, and a lock changes it too.
          : '$name has a new pairing code. Scan it again.';
      final keep = _pc!.label;
      await unpair();
      lastAddress = keep;
      notifyListeners();
      return;
    }
    final wait = Duration(seconds: min(8, 1 << min(_attempt++, 3)));
    _retry = Timer(wait, _dial);
  }

  /// The saved address stopped answering. The PC may have a new one, as the
  /// router hands addresses out again, so ask the network. If the PC answers
  /// from somewhere else, sign in there and keep that address.
  Future<_Open> _lookAround() async {
    final pc = _pc;
    final id = _pcId;
    final session = _session;
    if (pc == null || id == null) return _Open.unreachable;
    final there = await _find(pc, id);
    if (session != _session) return _Open.cancelled;
    if (there == null || (there.host == pc.host && there.port == pc.port)) {
      return _Open.unreachable;
    }
    _pc = there;
    final r = await _open();
    if (r == _Open.ok) {
      lastAddress = there.label;
      await _save();
    }
    return r;
  }

  /// Asks every address [_findAt] gives, on UDP at the PC's port number, and
  /// waits [findWithin] for the PC with [id] to answer. Null if it did not.
  Future<PcAddress?> _find(PcAddress pc, String id) async {
    RawDatagramSocket? socket;
    try {
      final s = socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
      s.broadcastEnabled = true;
      final found = Completer<PcAddress?>();
      s.listen((event) {
        if (event != RawSocketEvent.read) return;
        final d = s.receive();
        final here = d == null ? null : _here(d, id, pc.code);
        if (here != null && !found.isCompleted) found.complete(here);
      });
      final ask = utf8.encode(jsonEncode({'type': 'find', 'v': protocolVersion}));
      for (final to in await _findAt()) {
        try {
          s.send(ask, to, pc.port);
        } on SocketException {
          // One network down; the others may still have the PC.
        }
      }
      return await found.future.timeout(findWithin, onTimeout: () => null);
    } catch (_) {
      // Best effort, like _open: whatever went wrong, nobody answered.
      return null;
    } finally {
      socket?.close();
    }
  }

  /// The PC's answer, if [d] is one from the PC with [id]. The address is
  /// where the answer came from; the PC only says its port.
  static PcAddress? _here(Datagram d, String id, String code) {
    final Object? m;
    try {
      m = jsonDecode(utf8.decode(d.data));
    } on FormatException {
      return null;
    }
    if (m is! Map || m['type'] != 'here' || m['pc'] != id) return null;
    final port = m['port'];
    if (port is! int || port <= 0 || port > 65535) return null;
    return PcAddress(d.address.address, port, code);
  }

  void _onData(int session, dynamic raw) {
    if (session != _session || raw is! String) return;
    final Map<String, dynamic> msg;
    try {
      msg = jsonDecode(raw) as Map<String, dynamic>;
    } catch (_) {
      return;
    }
    switch (msg['type']) {
      case 'auth_ok' || 'auth_fail':
        final auth = _auth;
        if (auth != null && !auth.isCompleted) auth.complete(msg);
      case 'result':
        _pending.remove(msg['id'])?.complete(msg);
      case 'error':
        _pending.remove(msg['id'])?.completeError(
            DeckError(msg['message'] as String? ?? 'Something went wrong on your PC'));
      case 'deck_changed':
        onDeckChanged?.call();
    }
  }

  void _onClosed(int session) {
    if (session != _session) return;
    final auth = _auth;
    if (auth != null && !auth.isCompleted) auth.completeError(DeckError('closed'));
    _failPending('Lost the connection to your PC');
    _closeSocket();
    if (_state == LinkState.online) {
      _set(LinkState.reconnecting);
      _retry = Timer(const Duration(milliseconds: 600), _dial);
    }
  }

  void _failPending(String why) {
    final all = _pending.values.toList();
    _pending.clear();
    for (final c in all) {
      c.completeError(DeckError(why));
    }
  }

  void _closeSocket() {
    _sub?.cancel();
    _sub = null;
    _ch?.sink.close();
    _ch = null;
  }

  void _teardown() {
    _session++;
    _retry?.cancel();
    _failPending('Disconnected');
    _closeSocket();
  }

  // ── Requests ──────────────────────────────────────────────────────────────

  /// Sends one command and waits for its reply. During a short reconnect it
  /// waits a moment for the link to come back instead of failing the tap.
  Future<Map<String, dynamic>> send(String type, [Map<String, dynamic> args = const {}]) async {
    if (!online && _state == LinkState.reconnecting) {
      wake();
      await _backOnline(const Duration(seconds: 4));
    }
    final ch = _ch;
    if (!online || ch == null) throw DeckError('Not connected to your PC');
    final id = _nextId++;
    final c = Completer<Map<String, dynamic>>();
    _pending[id] = c;
    ch.sink.add(jsonEncode({'type': type, ...args, 'id': id}));
    return c.future.timeout(const Duration(seconds: 8), onTimeout: () {
      _pending.remove(id);
      throw DeckError('Your PC took too long to answer');
    });
  }

  Future<void> _backOnline(Duration within) async {
    if (online) return;
    final back = Completer<void>();
    void check() {
      if (online && !back.isCompleted) back.complete();
    }

    addListener(check);
    try {
      await back.future.timeout(within);
    } on TimeoutException {
      // send() reports it.
    } finally {
      removeListener(check);
    }
  }

  @override
  void dispose() {
    _teardown();
    super.dispose();
  }
}

/// Gives every screen the link and rebuilds them when its state changes.
class LinkScope extends InheritedNotifier<DeckLink> {
  const LinkScope({super.key, required DeckLink link, required super.child})
      : super(notifier: link);

  static DeckLink of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<LinkScope>()!.notifier!;

  /// Reads the link without subscribing to its changes.
  static DeckLink read(BuildContext context) =>
      context.getInheritedWidgetOfExactType<LinkScope>()!.notifier!;
}
