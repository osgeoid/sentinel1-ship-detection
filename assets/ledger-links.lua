--[[
Turn every "ledger X" in a chapter (X = a row ID of ledger.md such as L1 or L12) into a link to that
row on the sources page, sources.html#x, in the same language folder. Runs at render time, so the chapter
notebooks keep plain text and their translation fingerprints do not change.

tools/prepare.py writes the sources page from ledger.md, with an anchor on every row.
]]

local function is_ledger_word(el)
  return el and el.t == "Str" and el.text:match("ledger$") ~= nil
end

function Inlines(inlines)
  local out = pandoc.List()
  local i = 1
  while i <= #inlines do
    local a, b, c = inlines[i], inlines[i + 1], inlines[i + 2]
    if is_ledger_word(a) and b and (b.t == "Space" or b.t == "SoftBreak") and c and c.t == "Str" then
      local id, rest = c.text:match("^(%u%d+)(.*)$")
      if id then
        out:insert(a)
        out:insert(b)
        out:insert(pandoc.Link(id, "sources.html#" .. id:lower(), "", {class = "ledger-ref"}))
        if rest ~= "" then out:insert(pandoc.Str(rest)) end
        i = i + 3
        goto continue
      end
    end
    out:insert(a)
    i = i + 1
    ::continue::
  end
  return out
end
