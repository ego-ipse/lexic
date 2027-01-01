"""The vyx message lists, chosen by revision 800fc6d9.

Written by :mod:`tools.benchmark.cases.vyx.select`; run that, never edit this.
"""

from __future__ import annotations

from tools.benchmark.cases.corpora import vyx_lines
from tools.benchmark.cases.messages import Messages

VYX_MIXED = Messages(
    plain=(
        "!R o:|a|b L2<\nD:{a=temp}\na=^ab\nx=|b|a\n>",
        '!R %a L2<\n- k\nb="x a"\nT:x=o:x\n>',
        "!I o:wf s:@a r:@b L2<\nk=\n>",
        '!R %a L2<\na="ab k"\na=|a|st\nab=^k\n>',
        "!R o:|a|b L2<\nT:a=o:b\n>",
        "!I r:b L2<\nk/a: a=_\nb/x: temp=_\n>",
        "!P r:@a L2<\nx: ab\nab=_ x=^ab\ntemp=x\n>",
        "!I o:wf s:@a r:@b L2<\na/k: k=_\ntemp\n>",
        '!R o:|a|b L2<\nk="a ab"\nst: x=b\n>',
        "!R L2<\na= k=b\n\\# ab\n- x=\n>",
        "!R L2<\n$t [2]{a temp}:\n$t [2]{x note}:\nD:{b=ab}\nab a\n>",
        "!R %a L2<\nx/k: k=_\nk= b=st\nb: note=k\nT:b=o:st\n>",
        '!P r:@a L2<\n# note b\nb=^x\nab="st a"\n>',
        "!P &c n:3 L2<\nS:st={b a}\nst st\na/note: ab=_\n>",
        ("!I o:wf s:@a r:@b L2<\ntemp=|st|k\nk: st=|b|temp\nab=x\nab: ab=|k|x\n>"),
        "!P &c n:3 L2<\nT:st=o:x\nb=a\nab= b=x\n>",
        "!R L2<\nnote: st=b\n>",
        "!X:A L2<\nT:a=o:a\nD:{a=temp}\n# a b\n>",
        "!R L2<\nst\n>",
        "!I r:b L2<\n- temp\nb=_ temp=^note\ntemp: x\n- st\n>",
        "!I r:b L2<\n\\# temp\ntemp=|temp|note\nnote= temp=b\n>",
        "!R %a L2<\nk=ab\ntemp/x: ab=_\ntemp\n\\# ab\n>",
        "!P r:@a L2<\na=_ a=^note\n>",
        "!R %a L2<\ntemp=a\n\\# b\nst=b\n>",
        "!I o:wf s:@a r:@b L2<\nD:{x=st}\n>",
        "!R %a L2<\nk=|ab|st note=\nb=\nk=x\na=\n>",
        "!I o:wf s:@a r:@b L2<\nx=|note|st\n>",
        "!I r:b L2<\nnote: a=|b|st\ntemp=|note|a\n\\# ab\n>",
        "!P &c n:3 L2< $t [2]{temp a}:\\n- note\\nk/k: a=_ >",
        "!R L2< \\na >",
        "!P r:@a L2< - st b=b >",
        "!R %a L2< \\n$t [2]{ab b}: >",
        "!P r:@a L2< - temp st=ab\\nb: st=b >",
        "!R L2< st= >",
        "!I r:b L2< S:note={st b}\\n- b k=a >",
        "!R L2< a\\n\\# st\\n- temp >",
        "!P &c n:3 L2< D:{b=b} >",
        "!P &c n:3 L2< - ab note=ab\\n- x= >",
        "!R %a L2< k=st >",
        "!P r:@a L2< note b\\na note >",
        "!X:A L2< $t [2]{b x}:\\n- st=\\nk/a: x=_ >",
        "!R o:|a|b L2< D:{k=x}\\nb=^ab\\na=^a >",
        '!P r:@a L2< ab="k note"\\nst="ab ab"\\n- x\\nst=|b|temp >',
        "!I o:wf s:@a r:@b L2< ab=a\\nb: st=note >",
        "!I o:wf s:@a r:@b L2< - temp\\nnote= a=st\\nk/temp: b=_ >",
        "!R L2< ab= >",
        "!I r:b L2< st=|b|x\\nD:{ab=b} >",
        '!I r:b L2< x="a ab"\\nst: a=st\\nb=ab ab=st >',
        "!I r:b L2< T:temp=o:x >",
        "!P r:@a L2< k >",
        "!P &c n:3 L2< - temp=\\nb=k k=a\\nst=^ab >",
        "!P r:@a L2< ab=st a=b\\nnote=^temp\\nnote=_ b=^temp >",
        "!P &c n:3 L2< a=a st=temp >",
        "!R %a L2< ab: ab=|note|st >",
        "!I o:wf s:@a r:@b L2< S:x={temp st}\\nk=|b|note >",
        "!X:A L2< D:{temp=k} >",
        (
            "!R o:|a|b L2<\ntemp=|st|b st=\n\\# note\nk: st=|st|ab\na=|a|k"
            ' k=\na=_ temp=^a\n- st x=b\nnote="temp st"\n- k=\nst: ab=|ab|'
            "ab\nnote= k=x\nx=|temp|k\n# note a\n>"
        ),
        (
            "!I r:b L2<\nx=a\nnote\nb: note=|temp|note\nst=_ x=^k\nx=st\nte"
            "mp=|ab|temp\nx/x: x=_\n>"
        ),
        (
            "!R L2<\nb=|k|st st=\nk/k: a=_\nst: ab=|note|b\nnote/k: ab=_\n"
            "$t [2]{x b}:\n>"
        ),
        (
            "!I r:b L2<\nS:a={x st}\nS:b={st ab}\n- a\n- temp=\n- k\nx= a=n"
            "ote\nab=_ st=^st\n>"
        ),
        ("!R L2<\nT:st=o:note\nab: a=x\nx=|x|st\nx=_ b=^x\nab=ab\n- ab=\nD:{ab=st}\n>"),
        (
            "!I r:b L2<\n# k temp\n$t [2]{a x}:\nnote= k=k\ntemp: b\na: st"
            "\nb: x=k\nk\nst/note: a=_\n>"
        ),
        (
            "!P &c n:3 L2<\ntemp: note=|temp|st\n# x a\nab/note: b=_\nx=|"
            'st|k note=\nx=|a|x\nx note\nab= st=ab\nst= ab=st\na="a x"\nst='
            "b\nb/note: ab=_\n>"
        ),
        (
            '!R L2<\ntemp="st ab"\nx=_ ab=^b\nst b\na=a\nx=^k\nk: k=|st|not'
            "e\nD:{a=ab}\n\\# b\n>"
        ),
        (
            "!R %a L2<\nab: x=|note|x\n# b st\nT:ab=o:temp\n- k=\n- temp\nS"
            ":b={note ab}\na=_ k=^ab\nT:a=o:ab\nx=\na/temp: ab=_\n>"
        ),
        (
            "!I r:b L2<\nT:note=o:ab\n- a a=a\nst note\na=\nS:x={a x}\nab=|"
            'temp|k note=\nb=_ x=^note\ntemp= st=b\na temp\na: st\nx="x a"'
            "\n- temp\n>"
        ),
        (
            "!X:A L2< - st a=note\\na\\nnote=^b\\nb: note=x\\nb: temp=|te"
            "mp|temp\\n- ab\\nab=|note|b\\n- b= >"
        ),
        ("!X:A L2< D:{b=k}\\nb: x=|note|st\\nb: x=|ab|a\\nx=^ab\\nD:{ab=ab} >"),
        (
            "!R o:|a|b L2< - k ab=note\\na: k=|k|note\\nab=ab x=temp\\ns"
            "t x\\n- temp=\\nk= temp=st\\nk: temp=|b|b >"
        ),
        (
            "!R %a L2< $t [2]{note x}:\\ntemp: k=note\\nT:note=o:b\\nst="
            "x note=note\\nx\\nD:{st=ab}\\nab=k >"
        ),
        ("!R o:|a|b L2< ab=note\\nD:{temp=k}\\nx=temp temp=b\\nb: a=|b|st\\n >"),
        (
            "!R o:|a|b L2< b: ab=temp\\nab= x=temp\\nst\\nst note\\n# k a"
            "\\nx: note=note >"
        ),
        ("!P &c n:3 L2< st=\\nx=^temp\\nst= temp=a\\nnote=st a=temp\\n- ab= >"),
        ("!I r:b L2< - temp=\\ntemp\\nst=\\nst: b=|st|temp\\nD:{b=st} >"),
        ("!R o:|a|b L2< temp=^k\\n- st=\\n- k=\\na: st=|st|a\\nab: x=k >"),
        ("!R L2< $t [2]{b x}:\\n\\n$t [2]{ab x}:\\n# k ab\\ntemp\\nx\\ntemp >"),
    ),
    marked=(
        '!R %a L2<\n- k\nb="x a"\nT:x=o:x\n>',
        "!I o:wf s:@a r:@b L2<\nk=\n>",
        '!R %a L2<\na="ab k"\na=|a|st\nab=^k\n>',
        "!R o:|a|b L2<\nT:a=o:b\n>",
        "!I r:b L2<\nk/a: a=_\nb/x: temp=_\n>",
        "!P r:@a L2<\nx: ab\nab=_ x=^ab\ntemp=x\n>",
        "!I o:wf s:@a r:@b L2<\na/k: k=_\ntemp\n>",
        '!R o:|a|b L2<\nk="a ab"\nst: x=b\n>',
        "!R L2<\na= k=b\n\\# ab\n- x=\n>",
        "!R %a L2<\nx/k: k=_\nk= b=st\nb: note=k\nT:b=o:st\n>",
        '!P r:@a L2<\n# note b\nb=^x\nab="st a"\n>',
        "!P &c n:3 L2<\nS:st={b a}\nst st\na/note: ab=_\n>",
        ("!I o:wf s:@a r:@b L2<\ntemp=|st|k\nk: st=|b|temp\nab=x\nab: ab=|k|x\n>"),
        "!P &c n:3 L2<\nT:st=o:x\nb=a\nab= b=x\n>",
        "!R L2<\nnote: st=b\n>",
        "!R L2<\nst\n>",
        "!I r:b L2<\n- temp\nb=_ temp=^note\ntemp: x\n- st\n>",
        "!I r:b L2<\n\\# temp\ntemp=|temp|note\nnote= temp=b\n>",
        "!R %a L2<\nk=ab\ntemp/x: ab=_\ntemp\n\\# ab\n>",
        "!P r:@a L2<\na=_ a=^note\n>",
        "!R %a L2<\ntemp=a\n\\# b\nst=b\n>",
        "!R %a L2<\nk=|ab|st note=\nb=\nk=x\na=\n>",
        "!I o:wf s:@a r:@b L2<\nx=|note|st\n>",
        "!I r:b L2<\nnote: a=|b|st\ntemp=|note|a\n\\# ab\n>",
        '!P &c n:3 L2<\nk\ntemp="note note"\nst=\n>',
        "!P r:@a L2<\nk\nk/k: ab=_\n>",
        "!P r:@a L2<\n\\# note\nT:a=o:a\n>",
        '!R %a L2<\nnote=^a\ntemp="k note"\n- b ab=note\n>',
        "!P &c n:3 L2< $t [2]{temp a}:\\n- note\\nk/k: a=_ >",
        "!R L2< \\na >",
        "!P r:@a L2< - st b=b >",
        "!R %a L2< \\n$t [2]{ab b}: >",
        "!R L2< st= >",
        "!I r:b L2< S:note={st b}\\n- b k=a >",
        "!R L2< a\\n\\# st\\n- temp >",
        "!R %a L2< k=st >",
        "!P r:@a L2< note b\\na note >",
        '!P r:@a L2< ab="k note"\\nst="ab ab"\\n- x\\nst=|b|temp >',
        "!R L2< ab= >",
        "!I r:b L2< st=|b|x\\nD:{ab=b} >",
        "!I r:b L2< T:temp=o:x >",
        "!P r:@a L2< k >",
        "!P &c n:3 L2< a=a st=temp >",
        "!R %a L2< ab: ab=|note|st >",
        "!I o:wf s:@a r:@b L2< S:x={temp st}\\nk=|b|note >",
        "!I r:b L2< - ab=\\n\\# st\\nx: x >",
        "!P &c n:3 L2< - st= >",
        "!I o:wf s:@a r:@b L2< st\\nx >",
        "!X:A L2< S:a={ab k}\\nx: note=|temp|ab\\nb=note >",
        "!I r:b L2< - k=\\nab=_ ab=^st >",
        "!X:A L2< k= >",
        "!I r:b L2< ab=|temp|note >",
        "!I o:wf s:@a r:@b L2< S:x={st ab} >",
        "!P &c n:3 L2< x: x=|st|temp\\nnote=|a|st st=\\nk= >",
        "!R o:|a|b L2< ab: ab=|k|note\\ntemp note >",
        "!R o:|a|b L2< note: x\\na: a=temp >",
        (
            "!R o:|a|b L2<\ntemp=|st|b st=\n\\# note\nk: st=|st|ab\na=|a|k"
            ' k=\na=_ temp=^a\n- st x=b\nnote="temp st"\n- k=\nst: ab=|ab|'
            "ab\nnote= k=x\nx=|temp|k\n# note a\n>"
        ),
        (
            "!I r:b L2<\nx=a\nnote\nb: note=|temp|note\nst=_ x=^k\nx=st\nte"
            "mp=|ab|temp\nx/x: x=_\n>"
        ),
        (
            "!R L2<\nb=|k|st st=\nk/k: a=_\nst: ab=|note|b\nnote/k: ab=_\n"
            "$t [2]{x b}:\n>"
        ),
        (
            "!I r:b L2<\nS:a={x st}\nS:b={st ab}\n- a\n- temp=\n- k\nx= a=n"
            "ote\nab=_ st=^st\n>"
        ),
        (
            "!I r:b L2<\n# k temp\n$t [2]{a x}:\nnote= k=k\ntemp: b\na: st"
            "\nb: x=k\nk\nst/note: a=_\n>"
        ),
        (
            "!P &c n:3 L2<\ntemp: note=|temp|st\n# x a\nab/note: b=_\nx=|"
            'st|k note=\nx=|a|x\nx note\nab= st=ab\nst= ab=st\na="a x"\nst='
            "b\nb/note: ab=_\n>"
        ),
        (
            "!R %a L2<\nab: x=|note|x\n# b st\nT:ab=o:temp\n- k=\n- temp\nS"
            ":b={note ab}\na=_ k=^ab\nT:a=o:ab\nx=\na/temp: ab=_\n>"
        ),
        (
            "!I r:b L2<\nT:note=o:ab\n- a a=a\nst note\na=\nS:x={a x}\nab=|"
            'temp|k note=\nb=_ x=^note\ntemp= st=b\na temp\na: st\nx="x a"'
            "\n- temp\n>"
        ),
        ("!R %a L2<\n# x x\nx=|ab|x\nk: b\ntemp: k=temp\nx: a=|note|ab\n>"),
        (
            "!P &c n:3 L2<\nab=_ temp=^note\nnote=_ temp=^x\nb: k=|a|x\nT"
            ":note=o:st\nnote=_ x=^st\nnote=\nab x\n$t [2]{a temp}:\nnote="
            '_ x=^b\ntemp="note a"\nnote b\n>'
        ),
        ("!R o:|a|b L2< temp=^k\\n- st=\\n- k=\\na: st=|st|a\\nab: x=k >"),
        ("!R L2< $t [2]{b x}:\\n\\n$t [2]{ab x}:\\n# k ab\\ntemp\\nx\\ntemp >"),
        ("!I r:b L2< st=|note|ab st=\\na: ab=|st|x\\nk=_ note=^x\\n- st\\n- st a=x >"),
        ("!I o:wf s:@a r:@b L2< - k=\\nnote: a=|k|temp\\n\\nnote\\nnote=|k|ab >"),
        (
            '!P r:@a L2< - temp=\\nx: st\\nst=^x\\na=_ temp=^a\\na="note '
            'k"\\ntemp k\\n\\# a >'
        ),
        "!P r:@a L2< - note\\n- a=\\n\\# b\\nb=_ a=^ab\\nk=|k|st >",
        ('!R L2< - st\\nb=^note\\na="a st"\\nk=^st\\n$t [2]{st x}:\\ntemp=a temp=b >'),
        (
            '!P &c n:3 L2< st=_ b=^st\\ntemp="b ab"\\nab=|b|temp\\nnote='
            "|ab|note\\nk=|temp|b ab=\\nk: temp=|st|ab\\na: st=|st|k\\na="
            " >"
        ),
        (
            '!P r:@a L2< temp/temp: note=_\\nx="ab a"\\nk=^k\\nk=^a\\n$t '
            "[2]{x a}:\\nk ab >"
        ),
        ("!X:A L2< - st\\nx: ab\\n- note=\\ntemp temp\\n- temp\\n# x b >"),
    ),
)
"""Unlike packets of 1 to 12 lines, half of them in each newline spelling."""

VYX_LONG = Messages(
    plain=(
        vyx_lines(["x"] * 8, "\n"),
        vyx_lines(["x"] * 8, "\\n"),
        vyx_lines(["x"] * 32, "\n"),
        vyx_lines(["x"] * 32, "\\n"),
        vyx_lines(["a b"] * 8, "\n"),
        vyx_lines(["a b"] * 8, "\\n"),
        vyx_lines(["a b"] * 32, "\n"),
        vyx_lines(["a b"] * 32, "\\n"),
        vyx_lines(["k=v"] * 8, "\n"),
        vyx_lines(["k=v"] * 8, "\\n"),
        vyx_lines(["k=v"] * 32, "\n"),
        vyx_lines(["k=v"] * 32, "\\n"),
        vyx_lines(["k="] * 8, "\n"),
        vyx_lines(["k="] * 8, "\\n"),
        vyx_lines(["k="] * 32, "\n"),
        vyx_lines(["k="] * 32, "\\n"),
        vyx_lines(["a=b c=d"] * 8, "\n"),
        vyx_lines(["a=b c=d"] * 8, "\\n"),
        vyx_lines(["a=b c=d"] * 32, "\n"),
        vyx_lines(["a=b c=d"] * 32, "\\n"),
        vyx_lines(["a=|b|c"] * 8, "\n"),
        vyx_lines(["a=|b|c"] * 8, "\\n"),
        vyx_lines(["a=|b|c"] * 32, "\n"),
        vyx_lines(["a=|b|c"] * 32, "\\n"),
        vyx_lines(["a=^b"] * 8, "\n"),
        vyx_lines(["a=^b"] * 8, "\\n"),
        vyx_lines(["a=^b"] * 32, "\n"),
        vyx_lines(["a=^b"] * 32, "\\n"),
        vyx_lines(['a="b c"'] * 8, "\n"),
        vyx_lines(['a="b c"'] * 8, "\\n"),
        vyx_lines(['a="b c"'] * 32, "\n"),
        vyx_lines(['a="b c"'] * 32, "\\n"),
        vyx_lines(["a: b"] * 8, "\n"),
        vyx_lines(["a: b"] * 8, "\\n"),
        vyx_lines(["a: b"] * 32, "\n"),
        vyx_lines(["a: b"] * 32, "\\n"),
        vyx_lines(["a: b=c"] * 8, "\n"),
        vyx_lines(["a: b=c"] * 8, "\\n"),
        vyx_lines(["a: b=c"] * 32, "\n"),
        vyx_lines(["a: b=c"] * 32, "\\n"),
        vyx_lines(["a/b: c=_"] * 8, "\n"),
        vyx_lines(["a/b: c=_"] * 32, "\n"),
        vyx_lines(["T:n=o:a"] * 8, "\n"),
        vyx_lines(["T:n=o:a"] * 8, "\\n"),
        vyx_lines(["T:n=o:a"] * 32, "\n"),
        vyx_lines(["T:n=o:a"] * 32, "\\n"),
        vyx_lines(["- a"] * 8, "\n"),
        vyx_lines(["- a"] * 8, "\\n"),
        vyx_lines(["- a"] * 32, "\n"),
        vyx_lines(["- a"] * 32, "\\n"),
        vyx_lines(["- a b=c"] * 8, "\n"),
        vyx_lines(["- a b=c"] * 8, "\\n"),
        vyx_lines(["- a b=c"] * 32, "\n"),
        vyx_lines(["- a b=c"] * 32, "\\n"),
        vyx_lines(["# a b"] * 8, "\n"),
        vyx_lines(["# a b"] * 32, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 8, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 8, "\\n"),
        vyx_lines(["$t [2]{a b}:"] * 32, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 32, "\\n"),
        vyx_lines(["S:n={a b}"] * 8, "\n"),
        vyx_lines(["S:n={a b}"] * 8, "\\n"),
        vyx_lines(["S:n={a b}"] * 32, "\n"),
        vyx_lines(["S:n={a b}"] * 32, "\\n"),
    ),
    marked=(
        vyx_lines(["x"] * 8, "\n"),
        vyx_lines(["x"] * 8, "\\n"),
        vyx_lines(["x"] * 32, "\n"),
        vyx_lines(["x"] * 32, "\\n"),
        vyx_lines(["a b"] * 8, "\n"),
        vyx_lines(["a b"] * 8, "\\n"),
        vyx_lines(["a b"] * 32, "\n"),
        vyx_lines(["a b"] * 32, "\\n"),
        vyx_lines(["k=v"] * 8, "\n"),
        vyx_lines(["k=v"] * 32, "\n"),
        vyx_lines(["k="] * 8, "\n"),
        vyx_lines(["k="] * 32, "\n"),
        vyx_lines(["a=b c=d"] * 8, "\n"),
        vyx_lines(["a=b c=d"] * 32, "\n"),
        vyx_lines(["a=|b|c"] * 8, "\n"),
        vyx_lines(["a=|b|c"] * 8, "\\n"),
        vyx_lines(["a=|b|c"] * 32, "\n"),
        vyx_lines(["a=|b|c"] * 32, "\\n"),
        vyx_lines(["a=^b"] * 8, "\n"),
        vyx_lines(["a=^b"] * 8, "\\n"),
        vyx_lines(["a=^b"] * 32, "\n"),
        vyx_lines(["a=^b"] * 32, "\\n"),
        vyx_lines(['a="b c"'] * 8, "\n"),
        vyx_lines(['a="b c"'] * 8, "\\n"),
        vyx_lines(['a="b c"'] * 32, "\n"),
        vyx_lines(['a="b c"'] * 32, "\\n"),
        vyx_lines(["a: b"] * 8, "\n"),
        vyx_lines(["a: b"] * 8, "\\n"),
        vyx_lines(["a: b"] * 32, "\n"),
        vyx_lines(["a: b"] * 32, "\\n"),
        vyx_lines(["a: b=c"] * 8, "\n"),
        vyx_lines(["a: b=c"] * 32, "\n"),
        vyx_lines(["a/b: c=_"] * 8, "\n"),
        vyx_lines(["a/b: c=_"] * 32, "\n"),
        vyx_lines(["T:n=o:a"] * 8, "\n"),
        vyx_lines(["T:n=o:a"] * 32, "\n"),
        vyx_lines(["- a"] * 8, "\n"),
        vyx_lines(["- a"] * 8, "\\n"),
        vyx_lines(["- a"] * 32, "\n"),
        vyx_lines(["- a"] * 32, "\\n"),
        vyx_lines(["- a b=c"] * 8, "\n"),
        vyx_lines(["- a b=c"] * 32, "\n"),
        vyx_lines(["# a b"] * 8, "\n"),
        vyx_lines(["# a b"] * 32, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 8, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 8, "\\n"),
        vyx_lines(["$t [2]{a b}:"] * 32, "\n"),
        vyx_lines(["$t [2]{a b}:"] * 32, "\\n"),
        vyx_lines(["S:n={a b}"] * 8, "\n"),
        vyx_lines(["S:n={a b}"] * 8, "\\n"),
        vyx_lines(["S:n={a b}"] * 32, "\n"),
        vyx_lines(["S:n={a b}"] * 32, "\\n"),
    ),
)
"""One line kind over 8 and 32 lines."""
