import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';

import '../deck.dart';
import '../link.dart';
import '../pacing.dart';
import '../spotify.dart';
import '../theme.dart';
import '../widgets/canvas.dart';
import '../widgets/deck_key.dart';
import '../widgets/side_rail.dart';
import '../widgets/volume_knob.dart';
import 'media_screen.dart';
import 'spotify_screen.dart';
import 'trackpad_screen.dart';

/// A ready-made shortcut's picture, by the name the PC gives it
/// (deck.SHORTCUT_GLYPHS; keyface.py draws the same ones in the PC window).
const _shortcutGlyphs = <String, IconData>{
  'add': Icons.add_rounded,
  'close': Icons.close_rounded,
  'undo': Icons.undo_rounded,
  'back': Icons.arrow_back_rounded,
  'forward': Icons.arrow_forward_rounded,
  'prev': Icons.skip_previous_rounded,
  'next': Icons.skip_next_rounded,
  'reload': Icons.refresh_rounded,
  'search': Icons.search_rounded,
  'star': Icons.star_outline_rounded,
  'download': Icons.download_rounded,
  'upload': Icons.upload_rounded,
  'globe': Icons.public_rounded,
  'private': Icons.visibility_off_outlined,
  'full': Icons.open_in_full_rounded,
  'mic': Icons.mic_none_rounded,
  'headset': Icons.headset_mic_outlined,
  'call': Icons.call_outlined,
  'up': Icons.keyboard_arrow_up_rounded,
  'down': Icons.keyboard_arrow_down_rounded,
  'emoji': Icons.sentiment_satisfied_rounded,
  'pin': Icons.push_pin_outlined,
  'keyboard': Icons.keyboard_outlined,
  'play': Icons.play_arrow_rounded,
  'stop': Icons.stop_rounded,
  'heart': Icons.favorite_border_rounded,
  'shuffle': Icons.shuffle_rounded,
  'repeat': Icons.repeat_rounded,
  'queue': Icons.queue_music_rounded,
  'vol_down': Icons.volume_down_rounded,
  'vol_up': Icons.volume_up_rounded,
  'record': Icons.radio_button_checked_rounded,
  'stream': Icons.sensors_rounded,
  'leave': Icons.call_end_outlined,
  'scene': Icons.photo_library_outlined,
  'save': Icons.save_outlined,
  'video': Icons.videocam_outlined,
  'share': Icons.screen_share_outlined,
  'terminal': Icons.terminal_rounded,
  'code': Icons.code_rounded,
  'sidebar': Icons.view_sidebar_outlined,
  'split': Icons.splitscreen_rounded,
  'folder': Icons.create_new_folder_outlined,
  'inbox': Icons.mail_outline_rounded,
};

/// The home screen: keys edge to edge, like a Stream Deck, on a canvas grid.
/// The keys are the PC's deck (deck.json, edited in the PC window); the phone
/// draws them and sends back only a key's id. The grid fills everything right
/// of the rail and picks its rows and columns so keys stay close to square:
/// 6 × 3 on a phone on its side, 3 × 7 or so upright. A press shows as a
/// selection box, the same one the PC window draws.
class DeckScreen extends StatefulWidget {
  const DeckScreen({super.key});

  @override
  State<DeckScreen> createState() => _DeckScreenState();
}

/// Rows and columns for a grid of near-square keys filling [size].
({int cols, int rows}) deckGrid(Size size, {double gap = 10}) {
  final wide = size.width >= size.height;
  final short = wide ? size.height : size.width;
  final long = wide ? size.width : size.height;
  // At least 3 across the short side; tablets get more, around 150 dp a key.
  final across = max(3, (short / 150).round());
  final key = (short - gap * (across - 1)) / across;
  final along = max(1, ((long + gap) / (key + gap)).round());
  return wide ? (cols: along, rows: across) : (cols: across, rows: along);
}

class _DeckScreenState extends State<DeckScreen> with SingleTickerProviderStateMixin {
  late final DeckLink _link = LinkScope.read(context);
  late final DeckStore _store = DeckStore(_link);
  late final _boot = AnimationController(vsync: this, duration: const Duration(milliseconds: 900))..forward();
  // The deck and its icons. The PC says when it changes, and then this asks at
  // once, so nothing that can be slow waits in it.
  late final _poll = Poller(const Duration(seconds: 4), _fetch);
  // What the keys show of the PC: Media's light, the brightness, Spotify's art.
  late final _facePoll = Poller(const Duration(seconds: 4), _fetchFaces);
  // Live keys read every two seconds, and only while the deck shows one.
  late final _livePoll = Poller(const Duration(seconds: 2), _fetchLive);
  late final _bright = LatestSender<int>((v) => _link.send('brightness', {'action': 'set', 'value': v}));

  ({int cols, int rows}) _grid = (cols: 6, rows: 3);
  bool _mediaPlaying = false;
  SpStatus? _sp;
  int _brightness = 50;
  bool _turning = false;
  int? _beforeDim; // the level a quick tap on the brightness key goes back to
  final _micMuted = <String, bool>{};
  var _live = <String, LiveReading?>{};

  /// The PC is from before live keys (0.3.0) and refused the question.
  bool _noLive = false;
  String? _selected;
  Timer? _unselect;
  String? _note;
  Timer? _unnote;

  /// Out of reach for longer than a blink: the note that says so is up.
  bool _lost = false;
  Timer? _losing;

  static const _gap = 10.0;

  /// A second tap on an app's key within this long closes the app. The first
  /// one is sent at once all the same, so opening never waits to find out.
  static const _twice = Duration(milliseconds: 350);
  String? _tapped;
  final _sinceTap = Stopwatch();

  @override
  void initState() {
    super.initState();
    _store.load().then((_) {
      if (mounted) setState(() {});
      unawaited(_livePoll.now()); // the saved deck may have live keys
      unawaited(_facePoll.now());
    });
    _poll.start();
    _facePoll.start();
    _livePoll.start();
    _link.onDeckChanged = _poll.now;
  }

  @override
  void dispose() {
    if (_link.onDeckChanged == _poll.now) _link.onDeckChanged = null;
    _poll.stop();
    _facePoll.stop();
    _livePoll.stop();
    _unselect?.cancel();
    _unnote?.cancel();
    _losing?.cancel();
    _boot.dispose();
    super.dispose();
  }

  Future<void> _fetch() async {
    if (!_link.online) return;
    // The app a first tap brought forward may have a deck of its own: it waits
    // until a second tap could no longer land on one of its keys.
    if (_tapped != null && _sinceTap.elapsed < _twice) await Future<void>.delayed(_twice - _sinceTap.elapsed);
    if (!mounted) return;
    final was = _store.deck.deckId;
    final changed = await _store.refresh(cols: _grid.cols, rows: _grid.rows);
    if (changed && mounted) {
      setState(() {});
      // The PC moved to another app's deck: its name, for a moment.
      if (_store.deck.deckId != was) _say(_store.deck.deckName.toUpperCase(), seconds: 2);
      unawaited(_livePoll.now()); // a new live key reads at once, not in two seconds
      unawaited(_facePoll.now());
    }
    if (await _store.fetchIcons() && mounted) setState(() {});
  }

  Future<void> _fetchFaces() async {
    if (!_link.online) return;
    final slots = _store.deck.slots;
    final m = slots.any((k) => k?.page == 'media') ? await _link.send('media', {'action': 'state'}) : null;
    final b = _store.deck.hasBrightness && !_turning ? await _link.send('brightness', {'action': 'get'}) : null;
    if (!mounted) return;
    setState(() {
      _mediaPlaying = (m?['session'] as Map?)?['playing'] == true;
      if (b?['brightness'] is int && !_turning) _brightness = b!['brightness'] as int;
    });
    // Last: Spotify's answer comes from the internet and can take seconds.
    final s = slots.any((k) => k?.page == 'spotify') ? await _link.send('spotify', {'action': 'status'}) : null;
    if (!mounted) return;
    final raw = s?['spotify'] as Map<String, dynamic>?;
    setState(() => _sp = raw == null ? null : SpStatus.fromJson(raw));
  }

  Future<void> _fetchLive() async {
    if (!_link.online || _noLive || !_store.deck.slots.any((k) => k?.isLive == true)) return;
    final Map<String, dynamic> r;
    try {
      r = await _link.send('deck', {'action': 'live'});
    } on DeckError catch (e) {
      // A PC from before live keys says so once; it is not asked again.
      if (e.message.startsWith('Unknown deck action')) _noLive = true;
      return;
    }
    final next = LiveReading.allFrom(r['live']);
    if (mounted) setState(() => _live = next);
  }

  Future<void> _go(Widget page) async {
    _poll.stop();
    _facePoll.stop();
    _livePoll.stop();
    await Navigator.of(context).push(
      PageRouteBuilder(
        transitionDuration: const Duration(milliseconds: 340),
        reverseTransitionDuration: const Duration(milliseconds: 240),
        pageBuilder: (_, _, _) => page,
        transitionsBuilder: (_, a, _, child) {
          final c = CurvedAnimation(parent: a, curve: Curves.easeOutCubic);
          return FadeTransition(
            opacity: c,
            child: ScaleTransition(scale: Tween(begin: 0.97, end: 1.0).animate(c), child: child),
          );
        },
      ),
    );
    if (mounted) {
      _poll.start();
      _facePoll.start();
      _livePoll.start();
    }
  }

  void _select(String id) {
    _unselect?.cancel();
    setState(() => _selected = id);
    _unselect = Timer(const Duration(milliseconds: 700), () {
      if (mounted) setState(() => _selected = null);
    });
  }

  void _say(String text, {int seconds = 4}) {
    _unnote?.cancel();
    setState(() => _note = text);
    _unnote = Timer(Duration(seconds: seconds), () {
      if (mounted) setState(() => _note = null);
    });
  }

  Future<void> _press(KeySpec k) async {
    _select(k.id);
    if (k.kind == 'page') {
      // The page opens here; the PC is told only so its window shows the press.
      unawaited(_link.send('press', {'keyId': k.id}).then((_) {}, onError: (_) {}));
      await _go(switch (k.page) {
        'spotify' => const SpotifyScreen(),
        'trackpad' => const TrackpadScreen(),
        _ => const MediaScreen(),
      });
      return;
    }
    final twice = k.kind == 'app' && _tapped == k.id && _sinceTap.elapsed < _twice;
    _tapped = k.kind == 'app' && !twice ? k.id : null;
    _sinceTap
      ..reset()
      ..start();
    try {
      final r = await _link.send('press', {'keyId': k.id, if (twice) 'twice': true});
      if (r['micMuted'] is bool && mounted) setState(() => _micMuted[k.id] = r['micMuted'] as bool);
      if (k.isLive) unawaited(_livePoll.now()); // the sound moved: show where

    } on DeckError catch (e) {
      if (mounted) _say(e.message);
    }
  }

  /// To the main deck from an app's, or back to it.
  Future<void> _switch() async {
    final to = _store.deck.switchTo;
    if (to == null) return;
    try {
      await _link.send('deck', {'action': 'show', 'deck': to.id});
      unawaited(_poll.now());
    } on DeckError catch (e) {
      if (mounted) _say(e.message);
    }
  }

  void _setBrightness(int v) {
    setState(() {
      _brightness = v;
      _beforeDim = null;
    });
    _bright.push(v);
  }

  /// A quick tap dims the screen; the next brings it back.
  void _toggleDim(KeySpec k) {
    _select(k.id);
    final back = _beforeDim;
    final to = back ?? 10;
    setState(() {
      _beforeDim = back == null ? _brightness : null;
      _brightness = to;
    });
    _bright.push(to);
  }

  /// The PC's status has no rail on this page (Mosam, 22 Dec: the deck runs
  /// edge to edge). While the PC is out of reach for more than two seconds, a
  /// note says so; tapping it, or holding an empty slot, opens the PC sheet.
  void _watchLink(bool online) {
    if (online) {
      _losing?.cancel();
      _losing = null;
      _lost = false;
    } else if (!_lost && _losing == null) {
      _losing = Timer(const Duration(seconds: 2), () {
        if (mounted) setState(() => _lost = true);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final link = LinkScope.of(context);
    final online = link.online;
    _watchLink(online);
    final away = _store.deck.switchTo?.id == 'main';
    return PopScope(
      // Android's own back goes to the main deck first, then out of the app.
      canPop: !away,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) _switch();
      },
      child: _page(link, online),
    );
  }

  Widget _page(DeckLink link, bool online) {
    return Scaffold(
      backgroundColor: Note.canvas,
      body: GridCanvas(
        child: SafeArea(
          child: Stack(
            children: [
              Positioned.fill(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: AnimatedOpacity(
                    // Keys dim while the PC is out of reach.
                    opacity: online ? 1 : 0.4,
                    duration: const Duration(milliseconds: 300),
                    child: LayoutBuilder(builder: (context, box) => _gridOf(box.biggest)),
                  ),
                ),
              ),
              if (_lost && !online)
                Positioned(
                  left: 20,
                  bottom: _note == null ? 24 : 78,
                  child: GestureDetector(
                    onTap: () => showPcSheet(context, link),
                    child: StickyNote(text: 'RECONNECTING TO ${(link.pcName ?? 'your PC').toUpperCase()}', tilt: 1.5),
                  ),
                ),
              if (_note != null)
                Positioned(
                  left: 20,
                  bottom: 24,
                  child: GestureDetector(
                    onTap: () => setState(() => _note = null),
                    child: StickyNote(text: _note!),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _gridOf(Size size) {
    final grid = _grid = deckGrid(size, gap: _gap);
    final slots = _store.deck.slots;
    final way = _store.deck.switchCell(grid.cols * grid.rows);
    return Column(
      children: [
        for (var r = 0; r < grid.rows; r++) ...[
          if (r > 0) const SizedBox(height: _gap),
          Expanded(
            child: Row(
              children: [
                for (var c = 0; c < grid.cols; c++) ...[
                  if (c > 0) const SizedBox(width: _gap),
                  Expanded(
                    child: _bootIn(
                      r * grid.cols + c,
                      r * grid.cols + c == way
                          ? _switchKey()
                          : _slot(r * grid.cols + c < slots.length ? slots[r * grid.cols + c] : null),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ],
    );
  }

  Widget _switchKey() => DeckKey(
    onTap: _switch,
    child: NoteFace(
      label: _store.deck.switchTo!.name,
      icon: const _Glyph(Icons.grid_view_rounded, color: Deck.text, scale: 0.5),
    ),
  );

  Widget _slot(KeySpec? k) {
    if (k == null) {
      return GestureDetector(onLongPress: () => showPcSheet(context, _link), child: const DeckKey());
    }
    return SelectionBox(on: _selected == k.id, child: _key(k));
  }

  Widget _key(KeySpec k) {
    final fill = Note.fill(k.color);
    final ink = Note.on(k.color);
    final face = fill == null ? null : BoxDecoration(color: fill);
    switch (k.kind) {
      case 'page' when k.page == 'spotify':
        return _SpotifyKey(status: _sp, onTap: () => _press(k));
      case 'page' when k.page == 'trackpad':
        return DeckKey(
          face: face,
          onTap: () => _press(k),
          child: NoteFace(label: k.label, color: ink, icon: _TrackpadGlyph(ink)),
        );
      case 'page':
        return DeckKey(
          face: face ?? const BoxDecoration(color: Deck.brand),
          led: _mediaPlaying ? Deck.ok : null,
          onTap: () => _press(k),
          child: NoteFace(
            icon: _MediaGlyph(face == null ? Note.ink : ink),
            label: k.label,
            color: face == null ? Note.ink : ink,
          ),
        );
      case 'brightness':
        return DeckKey(
          face: face,
          child: NoteFace(
            label: k.label,
            color: ink,
            icon: VolumeKnob(
              value: _brightness,
              muted: _beforeDim != null,
              quietLabel: 'DIM',
              color: Deck.warn,
              onChanged: (v) {
                _turning = true;
                _select(k.id);
                _setBrightness(v);
                Future.delayed(const Duration(seconds: 1), () => _turning = false);
              },
              onMute: () => _toggleDim(k),
            ),
          ),
        );
      case 'shortcut':
        return DeckKey(
          face: face,
          onTap: () => _press(k),
          child: NoteFace(
            label: k.label == k.combo ? 'SHORTCUT' : k.label,
            color: ink,
            icon: _shortcutGlyphs[k.glyph] == null
                ? _Combo(k.combo ?? '', color: ink)
                : _Glyph(_shortcutGlyphs[k.glyph]!, color: ink),
          ),
        );
      case 'steps':
        return DeckKey(
          face: face,
          onTap: () => _press(k),
          child: NoteFace(
            label: k.label,
            color: ink,
            icon: _Glyph(Icons.format_list_numbered_rounded, color: ink),
          ),
        );
      case 'live':
        return DeckKey(
          face: face,
          onTap: () => _press(k),
          child: NoteFace(
            label: k.label,
            color: ink,
            icon: LiveFace(_live[k.id], color: ink, dark: fill == null),
          ),
        );
      case 'pc':
        final muted = _micMuted[k.id] == true;
        return DeckKey(
          face: face,
          led: muted ? Deck.warn : null,
          onTap: () => _press(k),
          child: NoteFace(
            // A Sound output key says where the sound is going now.
            label: _live[k.id]?.text ?? k.label,
            color: ink,
            icon: _Glyph(_pcIcon(k.action, muted), color: ink),
          ),
        );
      case 'app' || 'link':
        final png = k.icon == null ? null : _store.icons[k.icon];
        return DeckKey(
          face: face,
          led: k.missing ? Deck.warn : null,
          onTap: () => _press(k),
          child: NoteFace(
            label: k.label,
            color: ink,
            icon: Opacity(
              opacity: k.missing ? 0.35 : 1,
              child: png != null
                  ? LayoutBuilder(
                      builder: (context, box) {
                        final s = box.biggest.shortestSide * 0.5;
                        return Image.memory(
                          png,
                          width: s,
                          height: s,
                          filterQuality: FilterQuality.medium,
                          gaplessPlayback: true,
                        );
                      },
                    )
                  : k.kind == 'link'
                  ? _Glyph(Icons.public_rounded, color: ink)
                  : _Letter(k.label, color: ink),
            ),
          ),
        );
    }
    // A kind this phone doesn't know yet (a newer PC): shown, does nothing.
    return DeckKey(
      face: face,
      child: NoteFace(label: k.label, color: ink, icon: const SizedBox()),
    );
  }

  static IconData _pcIcon(String? action, bool muted) => switch (action) {
    'mute_mic' => muted ? Icons.mic_off_rounded : Icons.mic_none_rounded,
    'screenshot' => Icons.screenshot_monitor_rounded,
    'lock' => Icons.lock_outline_rounded,
    'screen_off' => Icons.desktop_access_disabled_outlined,
    'sound_out' => Icons.speaker_outlined,
    _ => Icons.circle_outlined,
  };

  /// Keys light up one after another when the deck first appears.
  Widget _bootIn(int i, Widget child) {
    final start = (i * 0.03).clamp(0.0, 0.55);
    final a = CurvedAnimation(
      parent: _boot,
      curve: Interval(start, start + 0.45, curve: Curves.easeOutCubic),
    );
    return AnimatedBuilder(
      animation: a,
      builder: (context, c) => Opacity(
        opacity: a.value,
        child: Transform.scale(scale: 0.9 + 0.1 * a.value, child: c),
      ),
      child: child,
    );
  }
}

/// Icon over a mono label: the face of a key on the canvas.
class NoteFace extends StatelessWidget {
  const NoteFace({super.key, required this.icon, required this.label, this.color = Deck.text});

  final Widget icon;
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final s = box.biggest.shortestSide;
        final labelSize = (s * 0.1).clamp(8.5, 11.5);
        return Stack(
          children: [
            Positioned.fill(
              child: Padding(
                padding: EdgeInsets.fromLTRB(6, 6, 6, labelSize * 2.4),
                child: Center(child: icon),
              ),
            ),
            Positioned(
              left: 6,
              right: 6,
              bottom: (s * 0.09).clamp(7.0, 14.0),
              child: Text(
                label.toUpperCase(),
                textAlign: TextAlign.center,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: mono(color: color.withValues(alpha: 0.85), size: labelSize, weight: FontWeight.w700),
              ),
            ),
          ],
        );
      },
    );
  }
}

/// A live key's face: the reading big, its unit small under it, and a bar
/// filled to its level. Two dots until the first reading comes.
class LiveFace extends StatelessWidget {
  const LiveFace(this.reading, {super.key, required this.color, this.dark = true});

  final LiveReading? reading;
  final Color color;

  /// A plain dark key: running hot shows in amber there. A note's ink is
  /// already dark, so on a note the bar stays ink.
  final bool dark;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final s = box.biggest.shortestSide;
      final r = reading;
      if (r == null) {
        return Text('··', style: mono(color: color.withValues(alpha: 0.35), size: s * 0.3, weight: FontWeight.w700));
      }
      final level = r.level;
      final bar = max(3.0, s * 0.05);
      return Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Flexible(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                r.text,
                maxLines: 1,
                style: TextStyle(fontFamily: 'Anton', color: color, fontSize: s * 0.5, height: 1.05),
              ),
            ),
          ),
          if (r.unit != null)
            Text(r.unit!, style: mono(color: color.withValues(alpha: 0.8), size: max(8.0, s * 0.11), weight: FontWeight.w700)),
          if (level != null) ...[
            SizedBox(height: bar),
            Container(
              width: s * 0.8,
              height: bar,
              alignment: Alignment.centerLeft,
              decoration: BoxDecoration(
                color: color.withValues(alpha: 0.18),
                borderRadius: BorderRadius.circular(bar),
              ),
              child: FractionallySizedBox(
                widthFactor: max(level, 0.02),
                heightFactor: 1,
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: dark && level >= 0.85 ? Deck.warn : color,
                    borderRadius: BorderRadius.circular(bar),
                  ),
                ),
              ),
            ),
          ],
        ],
      );
    },
  );
}

class _Glyph extends StatelessWidget {
  const _Glyph(this.icon, {required this.color, this.scale = 0.62});
  final IconData icon;
  final double scale;
  final Color color;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) => Icon(icon, color: color, size: box.biggest.shortestSide * scale),
  );
}

/// A trackpad and its two buttons, drawn in line like the icons beside it.
class _TrackpadGlyph extends StatelessWidget {
  const _TrackpadGlyph(this.color);
  final Color color;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final s = box.biggest.shortestSide * 0.56;
      return CustomPaint(size: Size(s, s * 0.74), painter: _TrackpadPainter(color));
    },
  );
}

class _TrackpadPainter extends CustomPainter {
  _TrackpadPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final line = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = w * 0.075;
    canvas.drawRRect(RRect.fromRectAndRadius(Offset.zero & size, Radius.circular(w * 0.12)), line);
    canvas.drawLine(Offset(0, h * 0.66), Offset(w, h * 0.66), line);
    canvas.drawLine(Offset(w / 2, h * 0.66), Offset(w / 2, h), line);
  }

  @override
  bool shouldRepaint(_TrackpadPainter old) => old.color != color;
}

/// An app with no icon to show yet: its first letter, big and condensed.
class _Letter extends StatelessWidget {
  const _Letter(this.label, {required this.color});
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) => Text(
      label.isEmpty ? '?' : label.characters.first.toUpperCase(),
      style: TextStyle(fontFamily: 'Anton', color: color, fontSize: box.biggest.shortestSide * 0.62, height: 1),
    ),
  );
}

/// A key combination in mono, one key per line when it is long.
class _Combo extends StatelessWidget {
  const _Combo(this.combo, {required this.color});
  final String combo;
  final Color color;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final parts = combo.split('+');
      final s = box.biggest.shortestSide;
      return FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(
          parts.length > 2 ? parts.join('+\n') : combo,
          textAlign: TextAlign.center,
          style: mono(color: color, size: (s * 0.2).clamp(11.0, 18.0), weight: FontWeight.w700),
        ),
      );
    },
  );
}

/// ▶❚❚ drawn to sit on a key.
class _MediaGlyph extends StatelessWidget {
  const _MediaGlyph(this.color);
  final Color color;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, box) {
      final s = box.biggest.shortestSide * 0.62;
      return CustomPaint(size: Size(s, s * 0.6), painter: _MediaGlyphPainter(color));
    },
  );
}

class _MediaGlyphPainter extends CustomPainter {
  _MediaGlyphPainter(this.color);
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width, h = size.height;
    final shape = Path()
      ..moveTo(w * 0.04, h * 0.08)
      ..lineTo(w * 0.46, h * 0.5)
      ..lineTo(w * 0.04, h * 0.92)
      ..close()
      ..addRRect(RRect.fromLTRBR(w * 0.58, h * 0.1, w * 0.7, h * 0.9, Radius.circular(w * 0.03)))
      ..addRRect(RRect.fromLTRBR(w * 0.82, h * 0.1, w * 0.94, h * 0.9, Radius.circular(w * 0.03)));
    canvas.drawPath(shape, Paint()..color = color);
  }

  @override
  bool shouldRepaint(_MediaGlyphPainter old) => old.color != color;
}

/// Shows the album art of whatever Spotify is playing, like the Spotify
/// plugin on a real Stream Deck. Falls back to a green face with the mark.
class _SpotifyKey extends StatelessWidget {
  const _SpotifyKey({required this.status, required this.onTap});
  final SpStatus? status;
  final VoidCallback onTap;

  static const _green = BoxDecoration(color: Color(0xFF1DB954));

  @override
  Widget build(BuildContext context) {
    final art = status?.art;
    return DeckKey(
      face: _green,
      led: status?.playing == true ? Deck.ok : null,
      onTap: onTap,
      child: LayoutBuilder(
        builder: (context, box) {
          final s = box.biggest.shortestSide;
          if (art == null) {
            return KeyFace(
              icon: SpotifyGlyph(size: s * 0.36, color: Colors.black, ink: Sp.green),
              label: 'SPOTIFY',
            );
          }
          return Stack(
            fit: StackFit.expand,
            children: [
              Image.network(art, fit: BoxFit.cover, gaplessPlayback: true, errorBuilder: (_, _, _) => const SizedBox()),
              const DecoratedBox(
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment(0, 0.1),
                    end: Alignment.bottomCenter,
                    colors: [Color(0x00000000), Color(0xD9000000)],
                  ),
                ),
              ),
              Positioned(
                top: (s * 0.09).clamp(6.0, 12.0),
                left: (s * 0.09).clamp(6.0, 12.0),
                child: SpotifyGlyph(size: (s * 0.18).clamp(14.0, 26.0)),
              ),
              Positioned(
                left: 4,
                right: 4,
                bottom: (s * 0.1).clamp(8.0, 16.0),
                child: Text(
                  'SPOTIFY',
                  textAlign: TextAlign.center,
                  style: capsLabel(color: Colors.white, size: (s * 0.11).clamp(9.0, 12.0)),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}
