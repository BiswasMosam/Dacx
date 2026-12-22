import 'package:flutter/material.dart';

import '../link.dart';
import '../theme.dart';
import 'deck_key.dart';

/// The slim column down the left edge. Everything that isn't a key lives
/// here (the logo or a back button, the page name, the link to the PC) so
/// the rest of the screen is all keys.
class SideRail extends StatelessWidget {
  const SideRail({super.key, this.title, this.back = false, this.mark, this.link = true});

  /// Page name, written up the rail. Null on the deck itself.
  final String? title;

  /// Show a back button instead of the logo.
  final bool back;

  /// A small brand mark under the back button, like the Spotify glyph.
  final Widget? mark;

  /// The PC's name and status light at the foot. Off before any PC is paired.
  final bool link;

  static const width = 64.0;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: width,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Column(
          children: [
            if (back) const BackKey() else const _Logo(),
            if (mark != null) ...[const SizedBox(height: 16), mark!],
            Expanded(
              child: title == null
                  ? const SizedBox()
                  : Align(
                      alignment: Alignment.topCenter,
                      child: Padding(
                        padding: const EdgeInsets.only(top: 18),
                        child: RotatedBox(
                          quarterTurns: 3,
                          child: Text(
                            title!,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: capsLabel(color: Deck.text, size: 12).copyWith(letterSpacing: 5),
                          ),
                        ),
                      ),
                    ),
            ),
            if (link) const _LinkStatus(),
          ],
        ),
      ),
    );
  }
}

/// The app mark, the same as the launcher icon: a 2 × 2 deck with one key
/// picked, held in the canvas selection box.
class _Logo extends StatelessWidget {
  const _Logo();

  @override
  Widget build(BuildContext context) {
    return const SizedBox(
      height: 44,
      child: Center(
        child: CustomPaint(size: Size(34, 34), painter: _MarkPainter()),
      ),
    );
  }
}

class _MarkPainter extends CustomPainter {
  const _MarkPainter();

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final gap = w * 0.12;
    final k = (w - gap) / 2;
    final fill = Paint();
    Rect picked = Rect.zero;
    for (var i = 0; i < 4; i++) {
      final c = i % 2, r = i ~/ 2;
      final box = Rect.fromLTWH(c * (k + gap), r * (k + gap), k, k);
      final on = c == 1 && r == 0;
      fill.color = on ? Deck.brand : const Color(0xFF24242C);
      canvas.drawRRect(RRect.fromRectAndRadius(box, Radius.circular(k * 0.18)), fill);
      if (on) picked = box;
    }
    final line = Paint()
      ..color = Deck.brand
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.2;
    final frame = picked.inflate(gap * 0.45);
    canvas.drawRect(frame, line);
    final h = w * 0.085;
    for (final p in [frame.topLeft, frame.topRight, frame.bottomLeft, frame.bottomRight]) {
      final handle = Rect.fromCenter(center: p, width: h, height: h);
      canvas.drawRect(handle, Paint()..color = const Color(0xFFF4F4F8));
      canvas.drawRect(handle, line);
    }
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

/// The PC's name written up the rail over a status light. Green when
/// connected, amber while reconnecting. Tap for the PC sheet.
class _LinkStatus extends StatelessWidget {
  const _LinkStatus();

  @override
  Widget build(BuildContext context) {
    final link = LinkScope.of(context);
    final online = link.online;
    final color = online ? Deck.ok : Deck.warn;
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () => showPcSheet(context, link),
      child: SizedBox(
        width: SideRail.width,
        child: Column(
          children: [
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 150),
              child: RotatedBox(
                quarterTurns: 3,
                child: Text(
                  online ? (link.pcName ?? 'Connected').toUpperCase() : 'RECONNECTING',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: capsLabel(color: online ? Deck.muted : Deck.warn, size: 10).copyWith(letterSpacing: 3),
                ),
              ),
            ),
            const SizedBox(height: 12),
            SizedBox.square(
              dimension: 36,
              child: Stack(
                alignment: Alignment.center,
                children: [
                  if (!online)
                    const SizedBox.square(
                      dimension: 22,
                      child: CircularProgressIndicator(strokeWidth: 1.5, color: Deck.warn),
                    ),
                  AnimatedContainer(
                    duration: const Duration(milliseconds: 250),
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: color,
                      boxShadow: [BoxShadow(color: color.withValues(alpha: 0.7), blurRadius: 8)],
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

void showPcSheet(BuildContext context, DeckLink link) {
  showModalBottomSheet<void>(
    context: context,
    backgroundColor: const Color(0xFF0E0E12),
    showDragHandle: true,
    // Short landscape phones: the sheet scrolls rather than overflowing.
    isScrollControlled: true,
    builder: (sheet) => SafeArea(
      child: SingleChildScrollView(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(24, 0, 24, 20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(link.online ? 'PAIRED PC' : 'RECONNECTING TO', style: capsLabel()),
              const SizedBox(height: 10),
              Text(
                link.pcName ?? link.pc?.host ?? 'Unknown',
                style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w700),
              ),
              const SizedBox(height: 4),
              Text(link.pc?.label ?? '', style: const TextStyle(color: Deck.muted)),
              const SizedBox(height: 22),
              SizedBox(
                width: double.infinity,
                child: OutlinedButton(
                  onPressed: () {
                    Navigator.of(sheet).pop();
                    link.unpair();
                  },
                  style: OutlinedButton.styleFrom(
                    foregroundColor: Deck.danger,
                    side: BorderSide(color: Deck.danger.withValues(alpha: 0.5)),
                    padding: const EdgeInsets.symmetric(vertical: 14),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                  ),
                  child: const Text('Unpair this PC'),
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}
