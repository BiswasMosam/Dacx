import 'dart:math';

import 'package:flutter/material.dart';

import '../theme.dart';

/// A faint square grid, like a design tool's canvas, behind the deck.
class GridCanvas extends StatelessWidget {
  const GridCanvas({super.key, required this.child, this.step = 24});

  final Widget child;
  final double step;

  @override
  Widget build(BuildContext context) => CustomPaint(
        painter: _GridPainter(step),
        child: child,
      );
}

class _GridPainter extends CustomPainter {
  _GridPainter(this.step);
  final double step;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = Note.canvas);
    final line = Paint()
      ..color = Note.grid
      ..strokeWidth = 1;
    for (var x = 0.5; x < size.width; x += step) {
      canvas.drawLine(Offset(x, 0), Offset(x, size.height), line);
    }
    for (var y = 0.5; y < size.height; y += step) {
      canvas.drawLine(Offset(0, y), Offset(size.width, y), line);
    }
  }

  @override
  bool shouldRepaint(_GridPainter old) => old.step != step;
}

/// A selected layer: a thin orange box just outside [child] with a square
/// handle at each corner. It shows a press, then fades.
class SelectionBox extends StatelessWidget {
  const SelectionBox({super.key, required this.child, required this.on, this.tag});

  final Widget child;
  final bool on;

  /// A small label hung off the top-left handle, like a cursor's name.
  final String? tag;

  static const _out = 5.0;
  static const _handle = 7.0;

  @override
  Widget build(BuildContext context) {
    return Stack(clipBehavior: Clip.none, children: [
      Positioned.fill(child: child),
      Positioned(
        left: -_out,
        top: -_out,
        right: -_out,
        bottom: -_out,
        child: IgnorePointer(
          child: AnimatedOpacity(
            opacity: on ? 1 : 0,
            duration: Duration(milliseconds: on ? 60 : 420),
            child: Stack(clipBehavior: Clip.none, children: [
              Positioned.fill(
                child: DecoratedBox(
                  decoration: BoxDecoration(border: Border.all(color: Note.select, width: 1.5)),
                ),
              ),
              for (final a in const [Alignment.topLeft, Alignment.topRight, Alignment.bottomLeft, Alignment.bottomRight])
                Align(
                  alignment: a,
                  child: Transform.translate(
                    offset: Offset(a.x * _handle / 2, a.y * _handle / 2),
                    child: Container(width: _handle, height: _handle, color: Note.select),
                  ),
                ),
              if (tag != null)
                Positioned(
                  left: 0,
                  top: -20,
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
                    color: Note.select,
                    child: Text(tag!, style: mono(color: Colors.white, size: 10, weight: FontWeight.w700)),
                  ),
                ),
            ]),
          ),
        ),
      ),
    ]);
  }
}

/// A sticky note stuck to the canvas, a little crooked: how the deck page
/// says something went wrong.
class StickyNote extends StatelessWidget {
  const StickyNote({super.key, required this.text, this.color = const Color(0xFFF2B630), this.tilt = -2.5});

  final String text;
  final Color color;
  final double tilt; // degrees

  @override
  Widget build(BuildContext context) => Transform.rotate(
        angle: tilt * pi / 180,
        child: Container(
          constraints: const BoxConstraints(maxWidth: 320),
          padding: const EdgeInsets.fromLTRB(12, 9, 12, 10),
          color: color,
          child: Text(text, style: mono(color: Note.ink, size: 12, weight: FontWeight.w700)),
        ),
      );
}
