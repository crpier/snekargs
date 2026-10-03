"""Generate standalone shell programs from a finite parser schema.

Only shell builtins and the shell's own completion helpers run at completion
time. Values and descriptions are quoted as data, never evaluated as code.
"""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from shlex import quote

from snekargs.schema import CLIField, Schema


@dataclass(frozen=True)
class _Node:
    commands: tuple[tuple[str, str, int], ...]
    options: tuple[tuple[CLIField, str, int], ...]
    positionals: tuple[tuple[CLIField, int], ...]


def _tables(schema: Schema) -> tuple[list[_Node], list[CLIField]]:
    nodes: list[_Node] = []
    values: list[CLIField] = []

    def visit(current: Schema) -> int:
        index = len(nodes)
        nodes.append(_Node((), (), ()))
        commands: list[tuple[str, str, int]] = []
        options: list[tuple[CLIField, str, int]] = []
        positionals: list[tuple[CLIField, int]] = []
        fields = current.fields
        if current.version is not None:
            fields += (
                CLIField("version", "option", "Show version and exit.", False, bool),
            )
        for field in fields:
            if field.kind == "command":
                for branch in field.branches:
                    commands.append(
                        (branch.schema.name, branch.description, visit(branch.schema))
                    )
            else:
                value_id = len(values)
                values.append(field)
                if field.kind == "option":
                    options.extend((field, flag, value_id) for flag in field.flags)
                else:
                    positionals.append((field, value_id))
        nodes[index] = _Node(tuple(commands), tuple(options), tuple(positionals))
        return index

    visit(schema)
    return nodes, values


def _fish_quote(text: str) -> str:
    # Fish single quotes only interpret escaped backslashes and single quotes.
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _bourne_script(schema: Schema, shell: str, name: str) -> str:
    nodes, values = _tables(schema)
    lines = [
        f"# Static {shell} completion for {schema.name}. Regenerate after CLI changes."
    ]
    lines += [
        f"{name}_meta() {{",
        "  kind=unknown; value_id=-1; target=-1",
        '  case "$node:$1" in',
    ]
    for index, node in enumerate(nodes):
        for field, flag, value_id in node.options:
            kind = "flag" if field.scalar is bool else "value"
            lines.append(
                f"    {quote(f'{index}:{flag}')}) kind={kind}; value_id={value_id} ;;"
            )
        for command, _, target in node.commands:
            lines.append(
                f"    {quote(f'{index}:{command}')}) kind=command; target={target} ;;"
            )
    lines += ["  esac", "}", f"{name}_pos() {{", "  value_id=-1", '  case "$node" in']
    for index, node in enumerate(nodes):
        if not node.positionals:
            continue
        lines.append(f"    {index})")
        for position, (field, value_id) in enumerate(node.positionals):
            operator = ">=" if field.repeated else "=="
            lines.append(
                f"      if (( position {operator} {position} )); "
                f"then value_id={value_id}; fi"
            )
        lines.append("      ;;")
    lines += ["  esac", "}", f"{name}_values() {{", '  case "$value_id" in']
    for value_id, field in enumerate(values):
        lines.append(f"    {value_id})")
        for choice in field.choices:
            lines.append(
                f'      {name}_offer "$attachment"{quote(choice)} '
                f"{quote(field.description)}"
            )
        if field.scalar is Path:
            lines.append('      paths=1; path_prefix="${prefix#"$attachment"}"')
        lines.append("      ;;")
    lines += [
        "  esac",
        "}",
        f"{name}_offer() {{",
        '  if [[ "$1" == "$prefix"* ]]; then',
        "    local existing",
        '    for existing in "${replies[@]}"; do',
        '      if [[ "$existing" == "$1" ]]; then return; fi',
        "    done",
        '    replies+=("$1"); descriptions+=("$2")',
        "  fi",
        "}",
        f"{name}_offers() {{",
        '  case "$node" in',
    ]
    for index, node in enumerate(nodes):
        lines.append(f"    {index})")
        for field, flag, value_id in node.options:
            offer = f"{name}_offer {quote(flag)} {quote(field.description)}"
            if field.repeated:
                lines.append(f"      {offer}")
            else:
                lines.append(
                    f'      if [[ "$seen" != *{quote("|" + str(value_id) + "|")}* ]]; '
                    f"then {offer}; fi"
                )
        for command, description, _ in node.commands:
            lines.append(f"      {name}_offer {quote(command)} {quote(description)}")
        lines.append("      ;;")
    lines += ["  esac", "}"]
    engine = r"""
@NAME@_resolve() {
  local node=0 position=0 ended=0 pending=-1 fresh=1 builtin=0
  local seen='|' token flag kind value_id target
  for token in "${tokens[@]}"; do
    if (( builtin )); then return; fi
    if (( fresh )) && [[ "$token" == completion ]]; then
      builtin=1; fresh=0; continue
    fi
    fresh=0
    if (( pending >= 0 )); then pending=-1; continue; fi
    if (( !ended )) && [[ "$token" == -- ]]; then ended=1; continue; fi
    if (( !ended )); then
      flag="${token%%=*}"
      @NAME@_meta "$flag"
      if [[ "$kind" == command && "$flag" == "$token" ]]; then
        node=$target; position=0; seen='|'; fresh=1; continue
      fi
      if [[ "$kind" == flag || "$kind" == value ]]; then
        seen="$seen$value_id|"
        if [[ "$kind" == value && "$flag" == "$token" ]]; then pending=$value_id; fi
        continue
      fi
      if [[ "$token" == -?* && "$token" != --* ]]; then
        local rest="${token#-}"
        while [[ -n "$rest" ]]; do
          flag="-${rest:0:1}"; rest="${rest:1}"
          @NAME@_meta "$flag"
          if [[ "$kind" != flag && "$kind" != value ]]; then break; fi
          seen="$seen$value_id|"
          if [[ "$kind" == value ]]; then
            if [[ -z "$rest" ]]; then pending=$value_id; fi
            rest=''; break
          fi
        done
        if [[ "$kind" == flag || "$kind" == value ]]; then continue; fi
      fi
      if [[ "$token" == --* ]]; then return; fi
    fi
    (( position += 1 ))
  done
  if (( builtin )); then
    @NAME@_offer bash ''; @NAME@_offer zsh ''; @NAME@_offer fish ''; return
  fi
  if (( pending >= 0 )); then value_id=$pending; @NAME@_values; return; fi
  if (( !ended )) && [[ "$prefix" == -*=* ]]; then
    flag="${prefix%%=*}"
    @NAME@_meta "$flag"
    if [[ "$kind" == value ]]; then attachment="$flag="; @NAME@_values; fi
    return
  fi
  if (( !ended )) && [[ "$prefix" == -?* && "$prefix" != --* ]]; then
    local rest="${prefix#-}" short_attachment='-'
    while [[ -n "$rest" ]]; do
      flag="-${rest:0:1}"; short_attachment="$short_attachment${rest:0:1}"
      rest="${rest:1}"
      @NAME@_meta "$flag"
      if [[ "$kind" == value ]]; then
        if [[ -n "$rest" ]]; then
          attachment="$short_attachment"; @NAME@_values; return
        fi
        break
      fi
      if [[ "$kind" != flag ]]; then break; fi
    done
  fi
  if (( !ended )); then
    @NAME@_offers
    @NAME@_offer --help 'Show help and exit.'
    if (( fresh )); then
      @NAME@_offer completion 'Print a static shell completion script.'
    fi
  fi
  @NAME@_pos
  @NAME@_values
}
""".replace("@NAME@", name)
    lines.append(engine)
    if shell == "bash":
        wrapper = r"""
@NAME@() {
  local -a tokens=() replies=() descriptions=() raw=()
  local prefix="${COMP_WORDS[COMP_CWORD]}" attachment='' paths=0 path_prefix=''
  local token candidate split_attachment='' index
  COMPREPLY=()
  # Bash may split an attached value at '='. Reassemble it without changing
  # the user's global COMP_WORDBREAKS, then strip only the replacement prefix.
  for (( index=1; index <= COMP_CWORD; index++ )); do
    token="${COMP_WORDS[index]}"
    if [[ "$token" == = && ${#raw[@]} -gt 0 && "${raw[${#raw[@]}-1]}" == -* ]]; then
      raw[${#raw[@]}-1]="${raw[${#raw[@]}-1]}="
    elif (( ${#raw[@]} )) && [[ "${COMP_WORDS[index-1]}" == = &&
         "${raw[${#raw[@]}-1]}" == -*= ]]; then
      if (( index == COMP_CWORD )); then split_attachment="${raw[${#raw[@]}-1]}"; fi
      raw[${#raw[@]}-1]="${raw[${#raw[@]}-1]}$token"
    else
      raw+=("$token")
    fi
  done
  if (( ${#raw[@]} )); then
    prefix="${raw[${#raw[@]}-1]}"
    tokens=("${raw[@]:0:${#raw[@]}-1}")
    if [[ "${COMP_WORDS[COMP_CWORD]}" == = ]]; then split_attachment="$prefix"; fi
  fi
  @NAME@_resolve
  for candidate in "${replies[@]}"; do
    COMPREPLY+=("${candidate#"$split_attachment"}")
  done
  if (( paths )); then
    while IFS= read -r candidate; do
      COMPREPLY+=("${attachment#"$split_attachment"}$candidate")
    done < <(compgen -f -- "$path_prefix")
    compopt -o filenames 2>/dev/null || :
  fi
}
complete -F @NAME@ -- @ROOT@
"""
    else:
        wrapper = r"""
@NAME@() {
  # Preserve the completion system options, especially EXTENDED_GLOB.
  setopt LOCAL_OPTIONS KSH_ARRAYS
  local -a tokens replies descriptions described
  local prefix="${PREFIX-${words[CURRENT-1]}}" attachment='' paths=0 path_prefix=''
  local candidate description index
  tokens=("${words[@]:1:$((CURRENT-2))}")
  tokens=("${(@Q)tokens[@]}")
  replies=(); descriptions=(); described=()
  @NAME@_resolve
  for (( index=0; index < ${#replies[@]}; index++ )); do
    candidate="${replies[index]//\\/\\\\}"
    candidate="${candidate//:/\\:}"
    description="${descriptions[index]}"
    described+=("$candidate:$description")
  done
  # Zsh's completion helpers expect native, one-based array semantics.
  unsetopt KSH_ARRAYS
  if (( ${#described[@]} )); then _describe 'arguments' described; fi
  if (( paths )); then
    if [[ -n "$attachment" ]]; then compset -P "${(b)attachment}"; fi
    _files
  fi
  return 0
}
compdef @NAME@ @ROOT@
"""
    lines.append(wrapper.replace("@NAME@", name).replace("@ROOT@", quote(schema.name)))
    return "\n".join(lines).rstrip() + "\n"


def _fish_script(schema: Schema, name: str) -> str:
    nodes, values = _tables(schema)
    q = _fish_quote
    short_lookup = [
        f"function {name}_short --argument-names node flag",
        '    switch "$node:$flag"',
    ]
    for index, node in enumerate(nodes):
        for field, flag, value_id in node.options:
            if len(flag) == 2:
                kind = "flag" if field.scalar is bool else "value"
                short_lookup += [
                    f"        case {q(f'{index}:{flag}')}",
                    f"            printf '%s\\t%s\\n' {kind} {value_id}",
                ]
    short_lookup += ["    end", "end"]
    lines = [
        f"# Static fish completion for {schema.name}. Regenerate after CLI changes.",
        f"function {name}_offer --argument-names prefix candidate description",
        '    set -l head (string sub -l (string length -- "$prefix") -- "$candidate")',
        '    if test "$head" = "$prefix"',
        '        printf \'%s\\t%s\\n\' "$candidate" "$description"',
        "    end",
        "end",
        f"function {name}_values --argument-names value_id prefix attachment",
        '    switch "$value_id"',
    ]
    for value_id, field in enumerate(values):
        lines.append(f"        case {value_id}")
        for choice in field.choices:
            lines.append(
                f'            {name}_offer "$prefix" "$attachment"{q(choice)} '
                f"{q(field.description)}"
            )
        if field.scalar is Path:
            lines += [
                '            set -l offset (math (string length -- "$attachment") + 1)',
                '            set -l path_prefix (string sub -s $offset -- "$prefix")',
                '            for path in (__fish_complete_path "$path_prefix")',
                '                printf \'%s%s\\n\' "$attachment" "$path"',
                "            end",
            ]
    lines += [
        "    end",
        "end",
        *short_lookup,
        f"function {name}",
        "    set -l tokens (commandline -opc)",
        "    set -e tokens[1]",
        "    set -l prefix (commandline -ct)",
        "    set -l node 0",
        "    set -l position 0",
        "    set -l ended 0",
        "    set -l pending -1",
        "    set -l fresh 1",
        "    set -l builtin 0",
        "    set -l seen",
        "    set -l kind unknown",
        "    set -l value_id -1",
        "    set -l target -1",
        "    for token in $tokens",
        "        if test $builtin = 1; return; end",
        '        if test $fresh = 1; and test "$token" = completion',
        "            set builtin 1; set fresh 0; continue",
        "        end",
        "        set fresh 0",
        "        if test $pending -ge 0; set pending -1; continue; end",
        '        if test $ended = 0; and test "$token" = --',
        "            set ended 1; continue",
        "        end",
        "        if test $ended = 0",
        "            set -l flag (string split -m 1 '=' -- \"$token\")[1]",
        "            set kind unknown; set value_id -1; set target -1",
        '            switch "$node:$flag"',
    ]
    for index, node in enumerate(nodes):
        for field, flag, value_id in node.options:
            kind = "flag" if field.scalar is bool else "value"
            lines += [
                f"                case {q(f'{index}:{flag}')}",
                f"                    set kind {kind}; set value_id {value_id}",
            ]
        for command, _, target in node.commands:
            lines += [
                f"                case {q(f'{index}:{command}')}",
                f"                    set kind command; set target {target}",
            ]
    lines += [
        "            end",
        '            if test "$kind" = command; and test "$flag" = "$token"',
        "                set node $target; set position 0; set seen",
        "                set fresh 1; continue",
        "            end",
        '            if contains -- "$kind" flag value',
        '                set -a seen "$value_id"',
        '                if test "$kind" = value; and test "$flag" = "$token"',
        "                    set pending $value_id",
        "                end",
        "                continue",
        "            end",
        '            if string match -rq -- "^-[^-]" "$token";'
        ' and not string match -q -- "--*" "$token"',
        '                set -l rest (string sub -s 2 -- "$token")',
        "                set -l valid 0",
        '                while test -n "$rest"',
        '                    set -l short -(string sub -l 1 -- "$rest")',
        '                    set rest (string sub -s 2 -- "$rest")',
        '                    set -l meta (string split "\t" -- '
        f'({name}_short $node "$short"))',
        "                    if test (count $meta) -ne 2; set valid 0; break; end",
        "                    set valid 1; set -a seen $meta[2]",
        '                    if test "$meta[1]" = value',
        '                        if test -z "$rest"; set pending $meta[2]; end',
        "                        break",
        "                    end",
        "                end",
        "                if test $valid = 1; continue; end",
        "            end",
        "            if string match -q -- '--*' \"$token\"; return; end",
        "        end",
        "        set position (math $position + 1)",
        "    end",
        "    if test $builtin = 1",
        "        for shell in bash zsh fish",
        f'            {name}_offer "$prefix" "$shell" \'\'',
        "        end",
        "        return",
        "    end",
        "    if test $pending -ge 0",
        f"        {name}_values $pending \"$prefix\" ''; return",
        "    end",
        "    if test $ended = 0; and string match -q -- '-*=*' \"$prefix\"",
        "        set -l flag (string split -m 1 '=' -- \"$prefix\")[1]",
        '        switch "$node:$flag"',
    ]
    for index, node in enumerate(nodes):
        for field, flag, value_id in node.options:
            if field.scalar is not bool:
                lines += [
                    f"            case {q(f'{index}:{flag}')}",
                    f'                {name}_values {value_id} "$prefix" "$flag="',
                ]
    lines += [
        "        end",
        "        return",
        "    end",
        '    if test $ended = 0; and string match -rq -- "^-[^-]" "$prefix";'
        ' and not string match -q -- "--*" "$prefix"',
        '        set -l rest (string sub -s 2 -- "$prefix")',
        "        set -l attachment -",
        '        while test -n "$rest"',
        '            set -l letter (string sub -l 1 -- "$rest")',
        '            set rest (string sub -s 2 -- "$rest")',
        '            set attachment "$attachment$letter"',
        '            set -l meta (string split "\t" -- '
        f'({name}_short $node "-$letter"))',
        "            if test (count $meta) -ne 2; break; end",
        '            if test "$meta[1]" = value',
        '                if test -n "$rest"',
        f'                    {name}_values $meta[2] "$prefix" "$attachment"; return',
        "                end",
        "                break",
        "            end",
        "        end",
        "    end",
        "    if test $ended = 0",
        '        switch "$node"',
    ]
    for index, node in enumerate(nodes):
        lines.append(f"            case {index}")
        for field, flag, value_id in node.options:
            offer = f'{name}_offer "$prefix" {q(flag)} {q(field.description)}'
            if field.repeated:
                lines.append(f"                {offer}")
            else:
                lines.append(
                    f"                if not contains -- {q(str(value_id))} $seen; "
                    f"{offer}; end"
                )
        for command, description, _ in node.commands:
            lines.append(
                f'                {name}_offer "$prefix" {q(command)} {q(description)}'
            )
    lines += [
        "        end",
        f"        {name}_offer \"$prefix\" --help 'Show help and exit.'",
        "        if test $fresh = 1",
        f'            {name}_offer "$prefix" completion '
        "'Print a static shell completion script.'",
        "        end",
        "    end",
        '    switch "$node"',
    ]
    for index, node in enumerate(nodes):
        if not node.positionals:
            continue
        lines.append(f"        case {index}")
        for position, (field, value_id) in enumerate(node.positionals):
            operator = "-ge" if field.repeated else "="
            lines += [
                f"            if test $position {operator} {position}",
                f"                {name}_values {value_id} \"$prefix\" ''",
                "            end",
            ]
    lines += [
        "    end",
        "end",
        f"complete -c {q(schema.name)} -f -a '({name})'",
    ]
    return "\n".join(lines) + "\n"


def render_script(schema: Schema, shell: str) -> str:
    """Render a shell-native, statically compiled completion program."""
    name = "_snekargs_" + sha256(schema.name.encode()).hexdigest()[:16]
    if shell == "fish":
        return _fish_script(schema, name)
    return _bourne_script(schema, shell, name)
