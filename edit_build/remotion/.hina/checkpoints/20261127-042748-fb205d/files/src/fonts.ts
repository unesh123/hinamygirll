import {loadFont} from "@remotion/fonts";
import {staticFile} from "remotion";

/** fonts block the first frame until they are registered, so type is never rendered in a fallback face */
export const fontsReady = Promise.all([
  loadFont({family: "Anton", url: staticFile("fonts/Anton.ttf")}),
  loadFont({family: "Archivo", url: staticFile("fonts/ArchivoBlack.ttf")}),
  loadFont({family: "Inter", url: staticFile("fonts/Inter.ttf")}),
  loadFont({family: "NotoJP", url: staticFile("fonts/NotoSansJP.ttf")}),
  loadFont({family: "Instrument", url: staticFile("fonts/InstrumentSerif-Italic.ttf"), style: "italic"}),
]);
