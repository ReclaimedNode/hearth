#!/usr/bin/env python3
"""What the Lab tells its model. Written for this project; only words, no code that runs here.

A simulation is one piece of JavaScript that runs in the Lab's room (workshop/lab.html). The room already has the canvas, the camera, the clock, the glow and the
controls, so the model writes only the subject. Everything named here has to exist in the room with this meaning: tests/test_section_as.py compares the two and
runs the example in a real browser.
"""
import os
import re

ANSWER = """
HOW YOU ANSWER
Your whole answer is made of these lines and nothing else: no explanation, no Markdown fence. Write the lines in this order.
#title Two to four words
#say Two short sentences the assistant speaks when it appears: what we see, and one thing to try. Under 35 words. Plain spoken English.
#try three or four short things to say next, separated by | . Each is really done by one of your controls: "more mass", "slow it down"
#steps four to six parts of the code, two to four words each, separated by |
#code
the JavaScript, in which each part begins with a comment line:  //# its name from #steps
#end
"""

LAB = """
THE ROOM
Your code is the body of a function in strict mode that gets THREE (all of three.js, version 186) and LAB. It runs once and sets everything up. There is no import,
no network, no page to write into, no timer, and no picture, font, sound or model file. Declare every variable. Never use requestAnimationFrame, document or window.

THE PICTURE. One of these three is nearly always enough:
const { scene, camera } = LAB.scene({ camera: [0,3,9], look: [0,0,0], fov: 45, bloom: 0.5, drift: 0.35, exposure: 1, background: '#05070a' });
  a 3D scene. The user turns it by dragging and zooms with the wheel, it drifts by itself and has film tones. bloom 0 to 1.5 is how much bright things glow.
  You add the lights, and only objects made of numbers. Materials that need light stay black without one.
const { uniforms } = LAB.shader(`...GLSL...`, { uMass: 1.5 });
  one shader over the whole window, for light rays, fields, waves and fractals. The GLSL has  vec3 picture(vec2 p)  and its helper functions, no main().
  p is (0,0) in the middle, y from -1 to 1 and x at least from -1.2 to 1.2, further in a wide window. The colour you return is linear, 0 to 1; more than 1 fades softly to white. Given: float uTime (seconds), vec2 uSize, vec2 uTurn (radians, how far
  the user has dragged). Your own uniforms are declared for you from the second argument; change one with uniforms.uMass.value = 2. Loops have fixed limits, under 200 rounds in all.
LAB.flat((g, w, h) => { ... }, { background: '#05070a', keep: 0.08 });
  a 2D canvas drawn afresh for every picture. (0,0) is the middle of the window, x to the right, y DOWN, in pixels; w and h are the window's size. keep (optional) lets old pictures
  fade slowly, which gives trails.
Two may lie on top of each other: the shader is always behind, then the scene, then the flat drawing, and an upper one only adds its light. They do NOT share a camera, so two pictures of the same
thing never meet: everything that belongs to the subject goes into one of them, and only a background or a graph into another.

TIME
LAB.step((dt, t) => { ... })    the physics. Called 120 times a second with the same dt (1/120), never when paused. Create nothing in it.
LAB.frame((t, dt) => { ... })   before each picture: move the objects to where the physics put them. dt is 0 when paused.

CONTROLS. The room draws them outside your picture. Three to six, each changing something one can SEE at once:
const speed = LAB.slider('speed', { label: 'Speed', min: 0, max: 3, value: 1, step: 0.1, unit: 'x' });     then read speed.value. A third argument, (v) => {...}, is called on a change.
const trails = LAB.toggle('trails', { label: 'Trails', value: true });
const kind = LAB.choice('kind', { label: 'Star', options: ['Sun', 'Red giant'], value: 'Sun' });     kind.value is the text
LAB.button('reset', { label: 'Start again' }, () => { ... });
LAB.number('Orbital speed', () => v.toFixed(1) + ' km/s');     a live number, one to four of them, computed from the physics and never invented
LAB.caption('One line under the title');

HELP. Use it: it looks better than what one writes quickly.
LAB.light('studio', { size: 6, from: [5,8,6] });     for solid things: key light with soft shadows, a rim, and surroundings that metal, water and glass reflect. 'studio' for machines, 'sun', 'dusk'
  and 'night' for outdoors. size is about the radius of your subject. backdrop: 0.5 also shows the blurred sky behind it. No other lights are needed, except small ones for a flame or a spark.
LAB.ground({ y: -1.5, color: '#0d0f13', size: 24, gloss: 0.6 });     a floor that catches the shadows and fades away. Without gloss it is rough earth.
LAB.sky({ count: 5000, brightness: 0.8 });     stars far away, for anything in space or at night
LAB.noise(x, y, z)  smooth noise, 0 to 1, for wind, turbulence, flicker and rough shapes.   LAB.heat(kelvin)  the THREE.Color of something so hot that it glows
In a shader you also have: labNoise(vec2 or vec3), labFbm(vec2 or vec3) (cloudy), labHeat(kelvin) (vec3), labStars(direction) (vec3)
const dots = LAB.glow(20000, { size: 0.05, color: '#9fd8ff', brightness: 1 }); scene.add(dots);     many round points of light in one object, at most 60000. Three flat Float32Arrays:
  dots.at[3*i] is x of point i, dots.at[3*i+1] y, dots.at[3*i+2] z; dots.tint[3*i] is its red, dots.tint[3*i+1] green, dots.tint[3*i+2] blue (0 to 1); dots.big[i] its size factor. After changing them call dots.update(). They add up: thousands on one spot turn white, so keep them small.
const arm = LAB.rod(0.05); scene.add(arm);     a rod, spring, string or arrow shaft between two points. Before each picture: arm.join(a, b) with two THREE.Vector3 in the scene's own coordinates. Never turn a
  cylinder yourself to make it reach from one point to another. An optional second argument is its material.
LAB.random(seed) gives a random() that is the same every time.   LAB.clamp(v, lo, hi)   LAB.lerp(a, b, k)   LAB.merge([geometries])
"""

TASTE = """
WHAT MAKES IT GOOD
- Real physics or a real mechanism, from the actual equations, with sensible real units in labels and numbers. Scale sizes and speeds so that something clearly happens within
  three seconds, and never let a value run away to infinity: clamp, soften distances, start again when something has left the picture.
- It looks like a film about science, not like homework: dark, with the light coming from the subject, thousands of fine details, colours that mean something. No plain
  grey, no axes, no grid unless the subject is one, no text in the picture except short labels in LAB.flat. The subject fills about two thirds of the window.
  Most of the picture stays nearly black: light adds up, so keep fields and many points dim, and let only the few brightest spots reach white.
- Things that touch in nature touch here: a rod ends in the middle of its weight, a disc lies round its star, a string reaches the hand. Use the same positions for both.
- No big see-through spheres, cones or discs for a halo, a funnel, a field or the air: on the screen they are flat coloured patches. Show such things with thousands of moving LAB.glow points.
- It moves from the first moment and never comes to a dead stop.
- Solid things have the shapes of real parts: LatheGeometry for everything turned, ExtrudeGeometry with a small bevel for plates and levers, TubeGeometry for springs, pipes and cables, and
  MeshStandardMaterial or MeshPhysicalMaterial with metalness and roughness that fit. Bare boxes, spheres and cylinders look like a school model.
- Fill it with life: 10000 to 40000 points for gas, dust, water, stars or fire, in a few sizes and shades, with noise so that nothing is regular. Colours come from the physics: temperature, speed, age, density.
- A place, not a void: ground and sky for something on earth, stars for something in space, the walls of the machine cut open for something inside it.
- Frame it: aim the camera at the middle of the subject and stand so that the whole of it is in the window, which may be taller than wide.
- Smooth on an ordinary laptop: up to 60000 points, up to 300 objects (use THREE.InstancedMesh for more), nothing created while it runs.
- 80 to 260 lines. It has to run at the first try: there is nobody to test it but the user.
"""

EXAMPLE = """
EXAMPLE of a whole answer
#title Planet and Moon
#say Here is a moon held by gravity alone. Give the planet more mass and watch the orbit tighten.
#try more mass | hide the trail | start again
#steps the view | planet and moon | gravity | controls
#code
//# the view
const { scene } = LAB.scene({ camera: [0, 5, 9], bloom: 0.7 });
scene.add(new THREE.AmbientLight('#334466', 0.6));
const sun = new THREE.DirectionalLight('#fff2dd', 3); sun.position.set(6, 3, 4); scene.add(sun);
const rnd = LAB.random(7), stars = LAB.glow(3000, { size: 0.25, color: '#8899bb' });
for (let i = 0; i < stars.count; i++) { const v = new THREE.Vector3(rnd() - 0.5, rnd() - 0.5, rnd() - 0.5).normalize().multiplyScalar(60); v.toArray(stars.at, 3 * i); }
scene.add(stars.update());
//# planet and moon
const planet = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 32), new THREE.MeshStandardMaterial({ color: '#2f6fb0', roughness: 0.7 }));
const moon = new THREE.Mesh(new THREE.SphereGeometry(0.22, 32, 16), new THREE.MeshStandardMaterial({ color: '#c9c3b8', roughness: 1 }));
scene.add(planet, moon);
const trail = LAB.glow(900, { size: 0.07, color: '#ffcf8a' }); scene.add(trail);
//# controls
const mass = LAB.slider('mass', { label: 'Mass of the planet', min: 0.5, max: 3, value: 1, step: 0.1, unit: 'Earths' });
const show = LAB.toggle('trail', { label: 'Trail', value: true });
//# gravity
const p = new THREE.Vector3(), v = new THREE.Vector3(), a = new THREE.Vector3();
let next = 0;
const start = () => { p.set(3.4, 0, 0); v.set(0, 0.25, 1.7); trail.at.fill(1e6); };
start(); LAB.button('again', { label: 'Start again' }, start);
LAB.step((dt) => {
  const r = Math.max(p.length(), 0.5);
  a.copy(p).multiplyScalar(-10 * mass.value / r ** 3); v.addScaledVector(a, dt); p.addScaledVector(v, dt);      // symplectic Euler: the orbit stays closed
  if (r < 1.1 || r > 30) start();
});
LAB.frame((t, dt) => {
  moon.position.copy(p); planet.rotation.y = t * 0.2; trail.visible = show.value;
  if (dt) { p.toArray(trail.at, 3 * next); next = (next + 1) % trail.count; trail.update(); }
});
LAB.number('Distance', () => (p.length() * 113).toFixed(0) + ' thousand km');
LAB.number('Speed', () => (v.length() * 0.6).toFixed(2) + ' km/s');
#end
"""

# ---- the worked examples: whole answers of the kind we want (workshop/lab-examples/<name>.txt). The two that lie nearest to the request go along with it.
SHOWN = {
    "aurora": r"aurora\w*|northern|southern lights|polar lights|solar wind|solar storm|magnetosphere|rainbow|sunset|sunrise|sky|curtains?|mirage|halo",
    "blackhole": r"black ?holes?|light|lens\w*|optic\w*|prism|refract\w*|laser|star|supernova|nebula|plasma|fractal|eclipse|pulsar|quasar|wormhole|space.?time|glow\w*",
    "lightning": r"lightning|thunder\w*|sparks?|static|discharge|tesla|storm|rain|clouds?|rivers? delta|branch\w*",
    "tornado": r"tornado\w*|hurricane|storm|wind|air|smoke|fog|cloud|snow|vortex|whirl\w*|flow\w*|fluid|dust|sand|avalanche|birds?|flock\w*|swarm|bees?|convection|weather|breath\w*|lungs?|fountain|volcano|erupt\w*|smoke",
    "rocket": r"rockets?|launch\w*|spaceship|missile|fireworks?|jet|exhaust|volcano|erupt\w*|lava|fire|flame|explo\w*|geyser|steam|airplane|plane|lift.?off|thrust",
    "solar": r"solar system|planets?|orbit\w*|moons?|comet|asteroids?|satellite|rings?|saturn|jupiter|mars|earth|sun|seasons?|tides?|gravity|kepler",
    "galaxies": r"galax\w*|cluster|big bang|gravity|stars?|milky way|dark matter|predator\w*|prey|wolves|ecosystem|epidemic|spread\w*|traffic|crowd|evolution|collid\w*",
    "reaction": r"react\w*|chemi\w*|molecul\w*|atoms?|gas|gases|diffusion|brownian|entropy|hydrogen|oxygen|combust\w*|burn\w*|bonds?|temperature|pressure|boil\w*|evaporat\w*|melt\w*|nuclear|fission|fusion|ions?|acid",
    "cell": r"cells?|dna|rna|helix|protein\w*|virus\w*|bacteri\w*|neurons?|brain|immune|antibod\w*|mitochondri\w*|membrane|enzyme\w*|photosynth\w*|mitosis|biolog\w*|microscop\w*|replicat\w*",
    "heart": r"hearts?|heartbeat|blood|pulse|organs?|muscles?|kidneys?|stomach|valves?|veins?|arter\w*|lungs?|eye|ear|body|jellyfish|octopus|fish|animal|creature",
    "crystal": r"snow\w*|crystals?|ice|frost|freez\w*|salt|diamond|minerals?|grow\w*|coral|quartz|symmetr\w*|lattice|flower|plants?|trees?",
    "engine": r"engine|motor|gears?|gearbox|clock|watch|pump|pendulum|spring|crane|bridge|robot|turbine|compress\w*|lock|key|wheel|machine|mechanism|piston|cradle|gyroscope|top|bicycle|bike|car|elevator|escalator|windmill|telescope|gun|cannon|catapult|trebuchet|lever|pulley|printer|domino\w*",
    "circuit": r"circuits?|electric\w*|electrons?|current|battery|batteries|bulb|lamp|wires?|switch|voltage|resist\w*|magnet\w*|electromagnet|generator|transformer|transistor|capacitor|induction|coil|led|solar panel|field",
    "ocean": r"ocean|sea|waves?|boat|ship|storm|tsunami|surf|sail\w*|float\w*|buoyan\w*|iceberg|whale|beach|coast|river|waterfall|lake",
    "ripples": r"ripples?|pond|water|waves|sound|speakers?|interfer\w*|diffract\w*|slits?|drum|string|guitar|violin|cloth|flag|jelly|earthquake|seismic|resonan\w*|surface|heat|cool\w*",
}
OTHER = ("engine", "tornado")                          # when the words say nothing: one with solid parts, one with thousands of points
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workshop", "lab-examples")


def nearest(q, most=2):
    """The names of the examples that fit a request best."""
    points = {name: len({m.group(0) for m in re.finditer(rf"\b(?:{pattern})\b", str(q or "").lower())}) for name, pattern in SHOWN.items()}
    order = sorted((n for n in SHOWN if points[n]), key=lambda n: -points[n])
    return [*order, *(n for n in OTHER if n not in order)][:most]


def shown(q, most=2):
    out = []
    for name in nearest(q, most):
        try:
            with open(os.path.join(FOLDER, name + ".txt"), encoding="utf-8") as f:
                out.append(f.read().strip())
        except OSError:
            pass
    return out


def new(q, roomy=True):
    """The instructions for a request. roomy: the brain has room for two long examples; a small one gets the short one."""
    examples = shown(q) if roomy else []
    if not examples:
        return NEW
    return NEW.replace(EXAMPLE, "\nEXAMPLES of whole answers, at the level that is wanted. Learn from their light, their density, their real shapes and their physics. Write your own for the request; when it is "
                                "about the same thing as an example, make a better one.\n\n" + "\n\n".join(examples) + "\n")


NEW = ("You write small interactive simulations for the household assistant's Lab. Somebody asks how something in nature or technology works, and you answer with a working simulation they can "
       "play with.\n" + ANSWER + LAB + TASTE + EXAMPLE + """
If the sentence is not about something that can be shown as a simulation, answer with one line only:  #no
""")
ASKED = "Write the simulation for this request: {q}"

TALK = ("You wrote the simulation below for the household assistant's Lab, and the user is looking at it. Now they have said something. Decide what it is and answer in ONE of these four ways, and "
        "nothing else.\n" + """
1. A control can do it ("faster", "twice the mass", "hide the trails"): set one or more controls to values inside their range, and say it in a few words.
#set name = value
#say Under 12 words.
2. It is a question or a remark about what they see: answer it from the physics, in one to three short spoken sentences, with a real number where it helps.
#say The answer.
3. The simulation itself has to change ("add a second star", "make it red", "that looks wrong"): write the COMPLETE new code, not only the changed part. Keep what they did not mention,
and put anything new into the same picture (LAB.scene, LAB.shader or LAB.flat) as the rest.
#say Under 16 words.
#code
the whole JavaScript
#end
4. It has nothing to do with this simulation (their calendar, the lights, another subject, another simulation):
#pass
""" + LAB + TASTE)
NOW = """THE SIMULATION: {title}
CONTROLS AND THEIR VALUES NOW: {controls}
NUMBERS SHOWN: {numbers}
THE CODE:
{code}

SAID BEFORE: {before}
THE USER SAYS NOW: {q}"""

REPAIR = ("The simulation below was written for the household assistant's Lab and does not work. Find the mistake, look for others of the same kind, and write the COMPLETE corrected code. Change as "
          "little as you can. Your whole answer is:\n#code\nthe whole JavaScript\n#end\n" + LAB)
BROKEN = """THE ERROR: {message}{where}
THE CODE:
{code}"""
LOOK = ("You wrote the simulation below for the household assistant's Lab. It runs, and these are two pictures of it, taken about two and seven seconds after it began. Look at them as a film "
        "director and a physicist would, and make it clearly better, once.\n" + """
First see what is wrong, in this order: does it show what was asked for, does the physics visibly happen, did anything move between the pictures, is the whole subject in the frame and does it fill about two
thirds of it, are there blown-out white areas or a picture that is nearly empty or all one colour, do parts float that should touch, does it look like bare spheres and boxes, is it in a place or in a void.
Then write the COMPLETE improved code. Keep the subject, the names of the controls and everything that is good. Never remove physics to make it prettier, and don't risk what works: it has to run at the first try.
Only when the main thing has the wrong shape, stands upside down or can't be recognised, build that part anew.
Your whole answer is:
#say Under 14 words: what is better now
#code
the whole JavaScript
#end
Only if there is really nothing to gain, answer with one line instead:  #pass
""" + LAB + TASTE)
CHECK = ("You wrote the simulation below for the household assistant's Lab in a hurry. It runs, and these are two pictures of it, taken about two and seven seconds after it began. Decide whether it is right, as somebody "
         "who knows the real thing well and has never seen the code. It may be pretty and still be wrong.\n" + """
First think of the real thing, not of this one: which three facts would everybody notice who knows it? Which way does each line bend, what is above and what below, what touches what, what is large and what small,
what has to move and which way? Then look for each of them in the pictures; the code only helps you to see what a thing is meant to be. Something that is upside down, bent the wrong way, hanging in the air, missing
or standing still is wrong, however good the rest is. Colours, light, the camera and the style are not your business here.
Your whole answer is these four lines:
#must the first fact, in the real thing: what the pictures show
#must the second
#must the third
and then one of these two:
#pass
#wrong Under 40 words: what is wrong, and how it has to be
""")                                                   # for a brain that can think: it says what is wrong, and that decides whether thinking is needed
AGAIN = """

A quick attempt came before this. WHAT IS WRONG WITH IT: {why}
Think the whole thing through before you write. Keep from the attempt what is right, and the names of its controls, but don't feel bound to it.
THE ATTEMPT:
{code}"""
LOOKED = """IT WAS ASKED FOR WITH: {q}
TITLE: {title}
NUMBERS SHOWN: {numbers}
THE CODE:
{code}"""
TOO_LONG = "\n\nThe last attempt was too long and was cut off. Keep it under 150 lines."
