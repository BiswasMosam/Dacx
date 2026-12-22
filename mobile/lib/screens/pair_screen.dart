import 'dart:math';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../link.dart';
import '../theme.dart';
import '../widgets/canvas.dart';
import '../widgets/deck_key.dart';
import '../widgets/side_rail.dart';
import 'deck_screen.dart' show NoteFace;
import 'scan_screen.dart';

/// First run: point the phone at the QR in Dacx on the PC, or type the
/// address and 6-digit code from the panel beside its deck. In the canvas
/// look, landscape first (Mosam holds the phone sideways): the scan key fills
/// the height on the left, the typed way in sits beside it.
class PairScreen extends StatefulWidget {
  const PairScreen({super.key});

  @override
  State<PairScreen> createState() => _PairScreenState();
}

class _PairScreenState extends State<PairScreen> {
  late final DeckLink _link = LinkScope.read(context);
  late final _address = TextEditingController(text: _link.lastAddress ?? '');
  final _code = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _address.dispose();
    _code.dispose();
    super.dispose();
  }

  Future<void> _connect(PcAddress pc) async {
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _error = null;
    });
    final err = await _link.pair(pc);
    if (!mounted) return;
    if (err != null) HapticFeedback.heavyImpact();
    setState(() {
      _busy = false;
      _error = err;
    });
  }

  void _manual() {
    final pc = PcAddress.fromInput(_address.text, _code.text);
    if (pc == null) {
      setState(() => _error = "Enter your PC's address and the 6-digit code.");
      return;
    }
    _connect(pc);
  }

  Future<void> _scan() async {
    final pc = await Navigator.of(context).push<PcAddress>(MaterialPageRoute(builder: (_) => const ScanScreen()));
    if (pc == null || !mounted) return;
    _address.text = pc.label;
    _code.text = pc.code;
    await _connect(pc);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Note.canvas,
      resizeToAvoidBottomInset: true,
      body: SafeArea(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const SideRail(title: 'PAIR', link: false),
            Expanded(
              child: GridCanvas(
                child: LayoutBuilder(
                  builder: (context, box) {
                    const g = 10.0;
                    final wide = box.maxWidth > box.maxHeight;
                    if (wide) {
                      final side = min(box.maxHeight - 2 * g, box.maxWidth * 0.42);
                      return Padding(
                        padding: const EdgeInsets.all(g),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            SizedBox(width: side, child: _scanKey()),
                            const SizedBox(width: g * 2.4),
                            Expanded(child: _form()),
                          ],
                        ),
                      );
                    }
                    final side = min(box.maxWidth - 2 * g, box.maxHeight * 0.38);
                    return Padding(
                      padding: const EdgeInsets.all(g),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          SizedBox(height: side, child: _scanKey()),
                          const SizedBox(height: g * 1.6),
                          Expanded(child: _form()),
                        ],
                      ),
                    );
                  },
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _scanKey() => DeckKey(
    onTap: _busy ? null : _scan,
    face: BoxDecoration(color: Note.fill('orange')),
    child: const NoteFace(
      icon: Icon(Icons.qr_code_scanner_rounded, size: 46, color: Note.ink),
      label: 'SCAN QR',
        color: Note.ink,
    ),
  );

  Widget _form() {
    final notice = _link.notice;
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(8, 12, 12, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (notice != null) ...[
            Align(
              alignment: Alignment.centerLeft,
              child: StickyNote(text: notice, tilt: -1.5),
            ),
            const SizedBox(height: 18),
          ],
          Text('OR TYPE IT IN', style: mono(size: 10, weight: FontWeight.w700)),
          const SizedBox(height: 16),
          Text('PC ADDRESS', style: mono(size: 10)),
          const SizedBox(height: 8),
          _NoteField(
            controller: _address,
            enabled: !_busy,
            hint: '192.168.1.11',
            height: 54,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            textInputAction: TextInputAction.next,
            style: mono(color: Deck.text, size: 17, weight: FontWeight.w700),
          ),
          const SizedBox(height: 18),
          Text('PAIRING CODE', style: mono(size: 10)),
          const SizedBox(height: 8),
          _NoteField(
            controller: _code,
            enabled: !_busy,
            hint: '000000',
            height: 68,
            keyboardType: TextInputType.number,
            maxLength: 6,
            textAlign: TextAlign.center,
            formatters: [FilteringTextInputFormatter.digitsOnly],
            style: const TextStyle(fontFamily: 'Anton', fontSize: 32, color: Deck.text, letterSpacing: 16, height: 1.2),
            onChanged: (v) {
              if (v.length == 6 && _address.text.trim().isNotEmpty) _manual();
            },
            onSubmitted: (_) => _manual(),
          ),
          const SizedBox(height: 20),
          SizedBox(
            height: 52,
            child: DeckKey(
              onTap: _busy ? null : _manual,
              face: BoxDecoration(color: Note.fill('green')),
              child: Center(
                child: _busy
                    ? const SizedBox.square(
                        dimension: 18,
                        child: CircularProgressIndicator(strokeWidth: 2, color: Note.ink),
                      )
                    : Text(
                        'CONNECT',
                        style: mono(color: Note.ink, size: 14, weight: FontWeight.w700),
                      ),
              ),
            ),
          ),
          AnimatedSize(
            duration: const Duration(milliseconds: 200),
            alignment: Alignment.topLeft,
            child: _error == null
                ? const SizedBox(width: double.infinity)
                : Padding(
                    padding: const EdgeInsets.only(top: 18),
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: StickyNote(text: _error!),
                    ),
                  ),
          ),
          const SizedBox(height: 18),
          Text(
            'Open Dacx on your PC: the address, code and QR are beside its deck. '
            'Both need the same WiFi.',
            style: mono(size: 11).copyWith(height: 1.5),
          ),
        ],
      ),
    );
  }
}

/// A text field as a plain note on the canvas. While it has the cursor it is
/// the selected layer: the orange box with its corner handles.
class _NoteField extends StatefulWidget {
  const _NoteField({
    required this.controller,
    required this.enabled,
    required this.hint,
    required this.style,
    required this.height,
    this.keyboardType,
    this.textInputAction,
    this.maxLength,
    this.textAlign = TextAlign.start,
    this.formatters,
    this.onChanged,
    this.onSubmitted,
  });

  final TextEditingController controller;
  final bool enabled;
  final String hint;
  final TextStyle style;
  final double height;
  final TextInputType? keyboardType;
  final TextInputAction? textInputAction;
  final int? maxLength;
  final TextAlign textAlign;
  final List<TextInputFormatter>? formatters;
  final ValueChanged<String>? onChanged;
  final ValueChanged<String>? onSubmitted;

  @override
  State<_NoteField> createState() => _NoteFieldState();
}

class _NoteFieldState extends State<_NoteField> {
  final _focus = FocusNode();

  @override
  void initState() {
    super.initState();
    _focus.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: widget.height,
      child: SelectionBox(
        on: _focus.hasFocus,
        child: ColoredBox(
          color: Deck.key,
          child: Center(
            child: TextField(
              controller: widget.controller,
              focusNode: _focus,
              enabled: widget.enabled,
              keyboardType: widget.keyboardType,
              textInputAction: widget.textInputAction,
              textAlign: widget.textAlign,
              maxLength: widget.maxLength,
              inputFormatters: widget.formatters,
              autocorrect: false,
              cursorColor: Deck.brand,
              style: widget.style,
              onChanged: widget.onChanged,
              onSubmitted: widget.onSubmitted,
              decoration: InputDecoration(
                hintText: widget.hint,
                hintStyle: widget.style.copyWith(color: Deck.faint),
                counterText: '',
                border: InputBorder.none,
                isDense: true,
                contentPadding: const EdgeInsets.symmetric(horizontal: 16),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
