import 'dart:async';
import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../link.dart';
import '../pacing.dart';
import '../theme.dart';
import '../widgets/canvas.dart';
import '../widgets/side_rail.dart';

/// The phone as the PC's trackpad (ADR 0035). One finger moves the pointer, a
/// tap clicks, two fingers scroll, a two-finger tap is a right click, and a
/// finger held still picks up what is under the pointer to drag it. The two
/// keys along the bottom are the mouse's buttons, for as long as they are held.
class TrackpadScreen extends StatefulWidget {
  const TrackpadScreen({super.key});

  @override
  State<TrackpadScreen> createState() => _TrackpadScreenState();
}

/// Sends what the fingers did, in order. Small moves are added up while the
/// PC is still answering, so a slow moment on the WiFi never builds a backlog
/// and no distance is lost.
class PointerSender {
  PointerSender(this._link, {this.onError});

  final DeckLink _link;
  final void Function(String message)? onError;

  /// Messages on their way at once: enough to stay smooth over a WiFi that
  /// takes a few frames to answer.
  static const _most = 3;

  double _dx = 0, _dy = 0, _sx = 0, _sy = 0;
  int _flying = 0;

  void move(double dx, double dy) {
    _dx += dx;
    _dy += dy;
    _pump();
  }

  void scroll(double dx, double dy) {
    _sx += dx;
    _sy += dy;
    _pump();
  }

  /// click, down or up. What was moved before it goes first.
  void button(String action, String button) {
    _flush();
    _send({'action': action, 'button': button});
  }

  void _pump() {
    if (_flying < _most) _flush();
  }

  void _flush() {
    // Whole pixels go; the rest waits for the next move.
    final dx = _dx.truncate(), dy = _dy.truncate();
    if (dx != 0 || dy != 0) {
      _dx -= dx;
      _dy -= dy;
      _send({'action': 'move', 'dx': dx, 'dy': dy});
    }
    final sx = _sx.truncate(), sy = _sy.truncate();
    if (sx != 0 || sy != 0) {
      _sx -= sx;
      _sy -= sy;
      _send({'action': 'scroll', 'dx': sx, 'dy': sy});
    }
  }

  Future<void> _send(Map<String, dynamic> what) async {
    // A move made while the PC is away is dropped, not made later.
    if (!_link.online) return;
    _flying++;
    try {
      await _link.send('pointer', what);
    } on DeckError catch (e) {
      if (_link.online) onError?.call(e.message);
    } finally {
      _flying--;
    }
    _pump();
  }
}

class _TrackpadScreenState extends State<TrackpadScreen> {
  late final _out = PointerSender(
    LinkScope.read(context),
    onError: (m) {
      if (mounted) toast(context, m);
    },
  );

  @override
  Widget build(BuildContext context) {
    final online = LinkScope.of(context).online;
    return Scaffold(
      backgroundColor: Note.canvas,
      body: SafeArea(
        child: Row(
          children: [
            const SideRail(back: true, title: 'TRACKPAD'),
            Expanded(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(0, 12, 12, 12),
                child: AnimatedOpacity(
                  opacity: online ? 1 : 0.4,
                  duration: const Duration(milliseconds: 300),
                  child: Column(
                    children: [
                      Expanded(child: TouchPad(_out)),
                      const SizedBox(height: 10),
                      SizedBox(
                        height: 64,
                        child: Row(
                          children: [
                            Expanded(child: MouseButton(_out, 'left')),
                            const SizedBox(width: 10),
                            Expanded(child: MouseButton(_out, 'right')),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class TouchPad extends StatefulWidget {
  const TouchPad(this.out, {super.key});
  final PointerSender out;

  @override
  State<TouchPad> createState() => _TouchPadState();
}

class _TouchPadState extends State<TouchPad> {
  static const _slop = 6.0; // a finger rolls this far in a tap
  static const _tap = Duration(milliseconds: 250);
  static const _hold = Duration(milliseconds: 420);
  static const _wheel = 3.0; // 40 dp is one notch of a wheel (120)

  final _fingers = <int, Offset>{};
  int _most = 0; // fingers down at once in this touch
  Duration _began = Duration.zero;
  Offset _strayed = Offset.zero;
  bool _moved = false;
  bool _dragging = false;
  Timer? _holding;

  @override
  void dispose() {
    _holding?.cancel();
    if (_dragging) widget.out.button('up', 'left');
    super.dispose();
  }

  void _down(PointerDownEvent e) {
    if (_fingers.isEmpty) {
      _most = 0;
      _began = e.timeStamp;
      _strayed = Offset.zero;
      _moved = false;
      _holding = Timer(_hold, () {
        if (_moved || _fingers.length != 1) return;
        HapticFeedback.mediumImpact();
        widget.out.button('down', 'left');
        setState(() => _dragging = true);
      });
    } else {
      _holding?.cancel();
    }
    setState(() => _fingers[e.pointer] = e.localPosition);
    _most = max(_most, _fingers.length);
  }

  void _move(PointerMoveEvent e) {
    if (!mounted || !_fingers.containsKey(e.pointer)) return;
    setState(() => _fingers[e.pointer] = e.localPosition);
    var d = e.localDelta;
    if (!_moved && !_dragging) {
      _strayed += d;
      if (_strayed.distance < _slop) return;
      _moved = true;
      _holding?.cancel();
      d = _strayed; // nothing of the move is lost to telling it from a tap
    }
    if (_fingers.length > 1 && !_dragging) {
      // Each finger reports its own part of the same move.
      final share = _wheel / _fingers.length;
      widget.out.scroll(-d.dx * share, d.dy * share);
    } else if (_most == 1 || _dragging) {
      // Slow is exact, fast goes far. Windows takes a third off a slow move.
      final gain = 1.8 + min(d.distance / 10, 2.0);
      widget.out.move(d.dx * gain, d.dy * gain);
    }
  }

  void _up(PointerEvent e, {bool cancelled = false}) {
    // A finger still down when the page left lifts after it has gone.
    if (!mounted || _fingers.remove(e.pointer) == null) return;
    setState(() {});
    if (_fingers.isNotEmpty) return;
    _holding?.cancel();
    if (_dragging) {
      widget.out.button('up', 'left');
      setState(() => _dragging = false);
    } else if (!cancelled && !_moved && e.timeStamp - _began < _tap) {
      HapticFeedback.lightImpact();
      widget.out.button('click', switch (_most) { 1 => 'left', 2 => 'right', _ => 'middle' });
    }
  }

  @override
  Widget build(BuildContext context) => Listener(
    behavior: HitTestBehavior.opaque,
    onPointerDown: _down,
    onPointerMove: _move,
    onPointerUp: _up,
    onPointerCancel: (e) => _up(e, cancelled: true),
    child: ClipRRect(
      borderRadius: BorderRadius.circular(20),
      child: DecoratedBox(
        position: DecorationPosition.foreground,
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: const Color(0x14FFFFFF)),
        ),
        child: GridCanvas(
          child: Stack(
            fit: StackFit.expand,
            children: [
              for (final at in _fingers.values)
                Positioned(
                  left: at.dx - 32,
                  top: at.dy - 32,
                  width: 64,
                  height: 64,
                  child: SelectionBox(
                    on: true,
                    child: ColoredBox(color: _dragging ? const Color(0x33FF5227) : Colors.transparent),
                  ),
                ),
            ],
          ),
        ),
      ),
    ),
  );
}

/// A mouse button: down for as long as it is held, so the other thumb can drag.
class MouseButton extends StatefulWidget {
  const MouseButton(this.out, this.button, {super.key});
  final PointerSender out;
  final String button;

  @override
  State<MouseButton> createState() => _MouseButtonState();
}

class _MouseButtonState extends State<MouseButton> {
  int? _finger;

  void _set(int? finger) {
    if (!mounted || (finger == null) == (_finger == null)) return;
    if (finger != null) HapticFeedback.lightImpact();
    widget.out.button(finger == null ? 'up' : 'down', widget.button);
    setState(() => _finger = finger);
  }

  @override
  void dispose() {
    if (_finger != null) widget.out.button('up', widget.button);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Listener(
    behavior: HitTestBehavior.opaque,
    onPointerDown: (e) => _set(_finger ?? e.pointer),
    onPointerUp: (e) => e.pointer == _finger ? _set(null) : null,
    onPointerCancel: (e) => e.pointer == _finger ? _set(null) : null,
    child: DecoratedBox(
      decoration: BoxDecoration(
        color: _finger == null ? Deck.key : const Color(0xFF2A2A32),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0x14FFFFFF)),
      ),
      child: Center(
        child: Text(
          widget.button.toUpperCase(),
          style: mono(color: Deck.muted, size: 11, weight: FontWeight.w700),
        ),
      ),
    ),
  );
}
