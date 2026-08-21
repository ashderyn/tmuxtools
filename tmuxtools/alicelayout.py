"""My custom tmux layout.

With --utility-panes=right (the default):

╭─────────┬──────┬─────────╮---
│         │ util │         │
│  shell  ├──────┤  shell  │  s
│         │ util │         │
╰─────────┴──────┴─────────╯---
 <--100--> <-60-> <--100-->

With --utility-panes=bottom, the shells stack in a single full-width column
and the utility panes share a fixed-height row along the bottom. Full-width
shells are copyable from terminals that are unaware of tmux panes:

╭───────────────────────────╮
│           shell           │
├───────────────────────────┤
│           shell           │
├────────────┬──────────────┤
│    util    │     util     │  5
╰────────────┴──────────────╯

"""
import argparse, subprocess, sys

UTILITY_HEIGHT = 5

def tmux(*args):
  """Runs a tmux command, returning its stdout."""
  return subprocess.run(
      ("tmux", *args), check=True, stdout=subprocess.PIPE, text=True).stdout

class Pane:
  _fields = ('id', 'index', 'width', 'height', 'active', 'start_command')

  def __init__(self, id, index, width, height, active, start_command):
    self.id = id
    self.index = int(index)
    self.width = width
    self.height = height
    self.active = (active == '1')
    self.start_command = start_command

  def __repr__(self):
    return ("Pane " if self.is_interactive else "Utility pane ") + self.id

  @property
  def is_interactive(self):
    return not self.start_command or '-l' in self.start_command.split()

  def activate(self):
    tmux("select-pane", "-t", self.id)
    self.active = True

def getPanes():
  format = ','.join(f'#{{pane_{field}}}' for field in Pane._fields)
  for line in tmux("list-panes", "-F", format).splitlines():
    yield Pane(*line.strip().split(',', len(Pane._fields) - 1))

def getWindowSize():
  height, width = (int(x) for x in
      tmux("display-message", "-p", "#{window_height},#{window_width}").strip().split(","))
  return height, width

def layoutChecksum(l):
  csum = 0
  for c in l:
    csum = (csum >> 1) + ((csum & 1) << 15) + ord(c)
    csum = csum & 0xFFFF
  return csum

def partition(l, n):
  """Partition l into n partitions of approximately equal size."""
  return [l[i*len(l)//n:(i+1)*len(l)//n] for i in range(n)]

def reorderPanes(orderedPanes):
  """Reorders panes in tmux to match the given order."""
  activePane = [p for p in orderedPanes if p.active][0]
  currentOrder = sorted(orderedPanes, key=lambda p : p.index)
  for i in range(len(orderedPanes)):
    current = currentOrder[i]
    desired = orderedPanes[i]
    if current != desired:
      swapIndex = currentOrder.index(desired)
      assert swapIndex > i
      tmux("swap-pane", "-s", current.id, "-t", desired.id)
      currentOrder[i] = desired
      desired.index = i
      currentOrder[swapIndex] = current
      current.index = swapIndex
  activePane.activate()

def rightLayout(windowHeight, windowWidth, mainPanes, utilityPanes):
  """Builds a layout string with the utility panes in a column on the right."""
  mainColumns = min(len(mainPanes), max((windowWidth - (60 if utilityPanes else 0)) // 101, 1))
  panesByColumn = partition(mainPanes, mainColumns)
  if utilityPanes:
    panesByColumn.insert(1, utilityPanes)

    reorderPanes([p for column in panesByColumn for p in column])

  formatComponents = []
  x = 0
  for c, panes in enumerate(panesByColumn):
    if c == 0:
      width = windowWidth - 101 * (mainColumns - 1) - (61 if utilityPanes else 0)
    elif c == 1 and utilityPanes:
      width = 60
    else:
      width = 100
    fmt = f"{width}x{windowHeight},{x},0"
    if len(panes) > 1:
      subcomponents = []
      y = 0
      for r, pane in enumerate(panes):
        y1 = (r+1)*(windowHeight + 1) // len(panes) - 1
        height = y1 - y
        subfmt = f"{width}x{height},{x},{y}"
        subcomponents.append(subfmt)
        y += height + 1
      fmt = f"{fmt}[{','.join(subcomponents)}]"
    formatComponents.append(fmt)
    x += width + 1

  columns = ",".join(formatComponents)
  return f"{windowWidth}x{windowHeight},0,0{{{columns}}}"

def bottomLayout(windowHeight, windowWidth, mainPanes, utilityPanes):
  """Builds a layout string with the utility panes in a row along the bottom.

  Shell panes stack in a single full-width column above the utility row.
  """
  if utilityPanes:
    reorderPanes(mainPanes + utilityPanes)

  mainHeight = windowHeight - (UTILITY_HEIGHT + 1 if utilityPanes else 0)

  formatComponents = []
  y = 0
  for r, pane in enumerate(mainPanes):
    y1 = (r+1)*(mainHeight + 1) // len(mainPanes) - 1
    height = y1 - y
    formatComponents.append(f"{windowWidth}x{height},0,{y}")
    y += height + 1

  if utilityPanes:
    subcomponents = []
    x = 0
    for c, pane in enumerate(utilityPanes):
      x1 = (c+1)*(windowWidth + 1) // len(utilityPanes) - 1
      width = x1 - x
      subcomponents.append(f"{width}x{UTILITY_HEIGHT},{x},{y}")
      x += width + 1
    utilityRow = f"{windowWidth}x{UTILITY_HEIGHT},0,{y}"
    if len(subcomponents) > 1:
      utilityRow = f"{utilityRow}{{{','.join(subcomponents)}}}"
    formatComponents.append(utilityRow)

  rows = ",".join(formatComponents)
  return f"{windowWidth}x{windowHeight},0,0[{rows}]"

def alicelayout():
  parser = argparse.ArgumentParser(description="Apply my custom tmux layout.")
  parser.add_argument("--utility-panes", choices=("right", "bottom"), default="right",
      help="where to put the utility panes (default: right)")
  args = parser.parse_args()

  windowHeight, windowWidth = getWindowSize()

  allPanes = list(getPanes())
  allPanes.sort(key=lambda p : p.index)

  mainPanes = [pane for pane in allPanes if pane.is_interactive]
  utilityPanes = [pane for pane in allPanes if not pane.is_interactive]

  if args.utility_panes == "bottom":
    # No space for clever formatting
    tooSmall = windowHeight < UTILITY_HEIGHT + 1 + 3 * len(mainPanes)
    layout = bottomLayout
  else:
    # No space for clever formatting
    tooSmall = windowWidth < 161
    layout = rightLayout

  if tooSmall:
    tmux("select-layout", "even-vertical")
    sys.exit(0)

  formatString = layout(windowHeight, windowWidth, mainPanes, utilityPanes)
  formatString = f"{layoutChecksum(formatString):04x},{formatString}"
  tmux("select-layout", formatString)
  tmux("refresh-client")
