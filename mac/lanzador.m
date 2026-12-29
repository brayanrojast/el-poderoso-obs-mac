// Lanzador nativo de las dos ediciones (Info.plist dice cuál): abre el motor (Python) y muestra su interfaz en una ventana.
// Con --diagnostico o --sin-ventana se convierte directamente en el motor, sin interfaz.
#import <AVFoundation/AVFoundation.h>
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#include <signal.h>
#include <unistd.h>

static NSString *const kReleases = @"https://github.com/brayanrojast/el-poderoso-obs-mac/releases";

@interface App : NSObject <NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler>
@property(strong) NSWindow *ventana;
@property(strong) WKWebView *web;
@property(strong) NSTextField *mensaje;
@property(strong) NSTask *motor;
@property(strong) NSURL *direccion;
@property(strong) id actividad;
@property BOOL cerrando;
@property int reinicios;
@property(strong) NSDate *arranque;
@end

static NSString *Nombre(void) { return [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleName"]; }
static NSString *Recursos(void) { return NSBundle.mainBundle.resourcePath; }
static NSString *Python(void) { return [Recursos() stringByAppendingPathComponent:@"python/bin/python3.13"]; }
static NSString *Codigo(void) { return [Recursos() stringByAppendingPathComponent:@"app"]; }

static NSDictionary *Entorno(void) {
  NSMutableDictionary *e = [NSProcessInfo.processInfo.environment mutableCopy];
  for (NSString *k in e.allKeys)
    if ([k hasPrefix:@"PYTHON"] || [k hasPrefix:@"GST_"] || [k hasPrefix:@"GI_"] || [k hasPrefix:@"DYLD_"]) [e removeObjectForKey:k];
  e[@"PYTHONDONTWRITEBYTECODE"] = @"1";
  e[@"PYTHONNOUSERSITE"] = @"1";
  e[@"PYTHONUTF8"] = @"1";
  e[@"PODEROSO_EDICION"] = [NSBundle.mainBundle objectForInfoDictionaryKey:@"PoderosoEdicion"];
  return e;
}

@implementation App

- (NSArray *)argumentos {
  NSMutableArray *a = [@[ @"-m", @"poderoso", @"--puerto-libre", @"--con-padre" ] mutableCopy];
  NSArray *mios = NSProcessInfo.processInfo.arguments;
  for (NSUInteger i = 1; i < mios.count; i++) {
    if ([mios[i] hasPrefix:@"-NS"] || [mios[i] hasPrefix:@"-Apple"]) { i++; continue; }
    if ([mios[i] hasPrefix:@"-psn"]) continue;
    [a addObject:mios[i]];
  }
  return a;
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
  [self menus];
  self.ventana = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1440, 860)
                                             styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                                                       NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
                                               backing:NSBackingStoreBuffered defer:NO];
  self.ventana.title = Nombre();
  self.ventana.releasedWhenClosed = NO;
  self.ventana.minSize = NSMakeSize(1120, 790);
  self.ventana.appearance = [NSAppearance appearanceNamed:NSAppearanceNameDarkAqua];
  self.ventana.backgroundColor = [NSColor colorWithRed:.106 green:.118 blue:.125 alpha:1];
  [self.ventana center];
  [self.ventana setFrameAutosaveName:@"principal"];

  WKWebViewConfiguration *c = [WKWebViewConfiguration new];
  c.websiteDataStore = WKWebsiteDataStore.nonPersistentDataStore;
  c.mediaTypesRequiringUserActionForPlayback = WKAudiovisualMediaTypeNone;
  [c.userContentController addScriptMessageHandler:self name:@"nativo"];
  self.web = [[WKWebView alloc] initWithFrame:self.ventana.contentView.bounds configuration:c];
  self.web.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
  self.web.UIDelegate = self;
  self.web.navigationDelegate = self;
  self.web.hidden = YES;
  [self.ventana.contentView addSubview:self.web];

  self.mensaje = [NSTextField wrappingLabelWithString:@"Preparando el motor de video…\nLa primera vez puede tardar un minuto."];
  self.mensaje.alignment = NSTextAlignmentCenter;
  self.mensaje.font = [NSFont systemFontOfSize:17];
  self.mensaje.frame = NSMakeRect(0, self.ventana.contentView.bounds.size.height / 2 - 40, self.ventana.contentView.bounds.size.width, 80);
  self.mensaje.autoresizingMask = NSViewWidthSizable | NSViewMinYMargin | NSViewMaxYMargin;
  [self.ventana.contentView addSubview:self.mensaje];

  [self.ventana makeKeyAndOrderFront:nil];
  [NSApp activateIgnoringOtherApps:YES];
  // Una producción en vivo no puede quedar en reposo
  self.actividad = [NSProcessInfo.processInfo beginActivityWithOptions:NSActivityUserInitiated | NSActivityLatencyCritical | NSActivityIdleDisplaySleepDisabled
                                                                reason:@"Producción en vivo"];
  [self arrancar];
}

- (void)arrancar {
  NSTask *t = [NSTask new];
  t.executableURL = [NSURL fileURLWithPath:Python()];
  t.currentDirectoryURL = [NSURL fileURLWithPath:Codigo()];
  t.arguments = [self argumentos];
  NSMutableDictionary *e = [Entorno() mutableCopy];
  // Dos cierres de golpe seguidos: se deja de usar el hardware de video
  if (self.reinicios >= 2) e[@"PODEROSO_SEGURO"] = @"1";
  t.environment = e;
  self.arranque = [NSDate date];
  NSPipe *p = [NSPipe pipe];
  t.standardOutput = p;
  t.standardInput = NSFileHandle.fileHandleWithNullDevice;
  __weak App *yo = self;
  __block NSMutableString *acumulado = [NSMutableString new];
  p.fileHandleForReading.readabilityHandler = ^(NSFileHandle *h) {
    NSData *d = h.availableData;
    if (!d.length) { h.readabilityHandler = nil; return; }
    NSString *s = [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding];
    if (s && acumulado.length < 4000) [acumulado appendString:s];
    NSRange r = [acumulado rangeOfString:@"LISTO "], f;
    if (r.location == NSNotFound) return;
    NSString *resto = [acumulado substringFromIndex:NSMaxRange(r)];
    f = [resto rangeOfString:@"\n"];
    if (f.location == NSNotFound) return;
    NSURL *u = [NSURL URLWithString:[resto substringToIndex:f.location]];
    [acumulado setString:@""];
    dispatch_async(dispatch_get_main_queue(), ^{
      yo.direccion = u;
      [yo.web loadRequest:[NSURLRequest requestWithURL:u]];
    });
  };
  t.terminationHandler = ^(NSTask *x) {
    dispatch_async(dispatch_get_main_queue(), ^{ [yo motorTermino:x]; });
  };
  self.motor = t;
  NSError *falla = nil;
  if (![t launchAndReturnError:&falla]) {
    self.motor = nil;
    [self fallo:[NSString stringWithFormat:@"No se pudo abrir el motor: %@", falla.localizedDescription]];
  }
}

- (void)motorTermino:(NSTask *)t {
  if (t != self.motor) return;
  self.motor = nil;
  if (self.cerrando) { [NSApp replyToApplicationShouldTerminate:YES]; return; }
  // Si llevaba rato funcionando, no se le acumulan los cierres antiguos
  if (-self.arranque.timeIntervalSinceNow > 600) self.reinicios = 0;
  if (++self.reinicios <= 5) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{ [self arrancar]; });
  } else {
    [self fallo:@"El motor se cerró varias veces seguidas. Revisa el archivo registro.log en Herramientas > Abrir carpeta de datos."];
  }
}

- (void)fallo:(NSString *)texto {
  self.web.hidden = YES;
  self.mensaje.hidden = NO;
  self.mensaje.stringValue = texto;
}

- (void)webView:(WKWebView *)w didFinishNavigation:(WKNavigation *)n { self.web.hidden = NO; self.mensaje.hidden = YES; [self.ventana makeFirstResponder:self.web]; }
- (void)webViewWebContentProcessDidTerminate:(WKWebView *)w { if (self.direccion) [w loadRequest:[NSURLRequest requestWithURL:self.direccion]]; }

// La ventana solo muestra la interfaz local; cualquier otro enlace va al navegador
- (void)webView:(WKWebView *)w decidePolicyForNavigationAction:(WKNavigationAction *)a decisionHandler:(void (^)(WKNavigationActionPolicy))d {
  NSURL *u = a.request.URL;
  if ([u.host isEqualToString:@"127.0.0.1"] || [u.scheme isEqualToString:@"about"] || [u.scheme isEqualToString:@"blob"]) { d(WKNavigationActionPolicyAllow); return; }
  if ([u.scheme isEqualToString:@"https"]) [NSWorkspace.sharedWorkspace openURL:u];
  d(WKNavigationActionPolicyCancel);
}

- (void)webView:(WKWebView *)w runOpenPanelWithParameters:(WKOpenPanelParameters *)p initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(NSArray<NSURL *> *))fin {
  NSOpenPanel *o = [NSOpenPanel openPanel];
  o.allowsMultipleSelection = p.allowsMultipleSelection;
  [o beginSheetModalForWindow:self.ventana completionHandler:^(NSModalResponse r) { fin(r == NSModalResponseOK ? o.URLs : nil); }];
}

- (void)userContentController:(WKUserContentController *)c didReceiveScriptMessage:(WKScriptMessage *)m {
  if (![m.frameInfo.securityOrigin.host isEqualToString:@"127.0.0.1"]) return;
  if ([m.body isEqual:@"microfono"]) [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL ok) {}];
}

// ---- menús
- (NSMenu *)menu:(NSString *)titulo en:(NSMenu *)barra {
  NSMenuItem *i = [NSMenuItem new];
  NSMenu *m = [[NSMenu alloc] initWithTitle:titulo];
  i.submenu = m;
  [barra addItem:i];
  return m;
}

- (void)menus {
  NSMenu *b = [NSMenu new];
  NSMenu *m = [self menu:Nombre() en:b];
  [m addItemWithTitle:[@"Acerca de " stringByAppendingString:Nombre()] action:@selector(orderFrontStandardAboutPanel:) keyEquivalent:@""];
  [[m addItemWithTitle:@"Buscar actualización…" action:@selector(actualizacion:) keyEquivalent:@""] setTarget:self];
  [m addItem:NSMenuItem.separatorItem];
  [self opcion:@"Ajustes…" panel:@"ajustes" tecla:@"," en:m];
  [m addItem:NSMenuItem.separatorItem];
  [m addItemWithTitle:@"Ocultar" action:@selector(hide:) keyEquivalent:@"h"];
  [m addItemWithTitle:[@"Salir de " stringByAppendingString:Nombre()] action:@selector(terminate:) keyEquivalent:@"q"];

  m = [self menu:@"Edición" en:b];
  [m addItemWithTitle:@"Deshacer" action:@selector(undo:) keyEquivalent:@"z"];
  [m addItemWithTitle:@"Cortar" action:@selector(cut:) keyEquivalent:@"x"];
  [m addItemWithTitle:@"Copiar" action:@selector(copy:) keyEquivalent:@"c"];
  [m addItemWithTitle:@"Pegar" action:@selector(paste:) keyEquivalent:@"v"];
  [m addItemWithTitle:@"Seleccionar todo" action:@selector(selectAll:) keyEquivalent:@"a"];

  m = [self menu:@"Herramientas" en:b];
  [self opcion:@"Revisar todo" panel:@"revisar" tecla:@"r" en:m];
  [self opcion:@"Conectar iPhones" panel:@"iphones" tecla:@"i" en:m];
  [self opcion:@"Asistente de latencia" panel:@"latencia" tecla:@"l" en:m];
  [self opcion:@"Modo demo (activar o quitar)" panel:@"demo" tecla:@"d" en:m];
  [self opcion:@"Diagnóstico" panel:@"diagnostico" tecla:@"" en:m];
  [m addItem:NSMenuItem.separatorItem];
  [[m addItemWithTitle:@"Abrir grabaciones" action:@selector(grabaciones:) keyEquivalent:@"g"] setTarget:self];
  [[m addItemWithTitle:@"Abrir carpeta de datos" action:@selector(datos:) keyEquivalent:@""] setTarget:self];

  m = [self menu:@"Ventana" en:b];
  [m addItemWithTitle:@"Minimizar" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
  [m addItemWithTitle:@"Pantalla completa" action:@selector(toggleFullScreen:) keyEquivalent:@"f"];
  NSApp.mainMenu = b;
}

- (void)opcion:(NSString *)t panel:(NSString *)p tecla:(NSString *)k en:(NSMenu *)m {
  NSMenuItem *i = [m addItemWithTitle:t action:@selector(panel:) keyEquivalent:k];
  i.target = self;
  i.representedObject = p;
}
- (void)panel:(NSMenuItem *)i {
  [self.ventana makeKeyAndOrderFront:nil];
  [self.web evaluateJavaScript:[NSString stringWithFormat:@"window.menu('%@')", i.representedObject] completionHandler:nil];
}
- (void)actualizacion:(id)s { [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:kReleases]]; }
- (void)abrir:(NSString *)r {
  r = r.stringByExpandingTildeInPath;
  [NSFileManager.defaultManager createDirectoryAtPath:r withIntermediateDirectories:YES attributes:nil error:nil];
  [NSWorkspace.sharedWorkspace openURL:[NSURL fileURLWithPath:r isDirectory:YES]];
}
- (void)grabaciones:(id)s { [self abrir:[@"~/Movies" stringByAppendingPathComponent:Nombre()]]; }
- (void)datos:(id)s { [self abrir:[@"~/Library/Application Support" stringByAppendingPathComponent:Nombre()]]; }

// ---- cierre
- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)a { return YES; }

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)a {
  if (!self.motor || self.cerrando) return NSTerminateNow;
  if (self.web.hidden) { [self apagar]; return NSTerminateLater; }
  __block BOOL respondido = NO;
  void (^decidir)(id) = ^(id activo) {
    if (respondido) return;
    respondido = YES;
    if ([activo isKindOfClass:NSNumber.class] && [activo boolValue]) {
      NSAlert *x = [NSAlert new];
      x.messageText = @"Estás transmitiendo o grabando";
      x.informativeText = @"Si sales, se corta la transmisión. La grabación se guarda.";
      [x addButtonWithTitle:@"Seguir aquí"];
      [x addButtonWithTitle:@"Salir"];
      if ([x runModal] == NSAlertFirstButtonReturn) {
        [NSApp replyToApplicationShouldTerminate:NO];
        [self.ventana makeKeyAndOrderFront:nil];
        return;
      }
    }
    [self apagar];
  };
  [self.web evaluateJavaScript:@"!!(E && (E.grabacion.activa || E.destinos.some(d => d.tx)))" completionHandler:^(id r, NSError *e) { decidir(r); }];
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ decidir(nil); });
  return NSTerminateLater;
}

- (void)apagar {
  self.cerrando = YES;
  [self fallo:@"Guardando y cerrando…"];
  NSTask *t = self.motor;
  [t terminate];
  // Una grabación larga necesita tiempo para pasar a MP4
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 180 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ if (t.running) kill(t.processIdentifier, SIGKILL); });
}
@end

int main(int argc, char *argv[]) {
  @autoreleasepool {
    BOOL directo = NO;
    for (int i = 1; i < argc; i++)
      if (!strcmp(argv[i], "--diagnostico") || !strcmp(argv[i], "--sin-ventana")) directo = YES;
    if (directo) {
      NSDictionary *e = Entorno();
      const char **a = calloc(argc + 3, sizeof(char *)), **v = calloc(e.count + 1, sizeof(char *));
      int n = 0, k = 0;
      a[n++] = Python().fileSystemRepresentation;
      a[n++] = "-m";
      a[n++] = "poderoso";
      for (int i = 1; i < argc; i++)
        if (strcmp(argv[i], "--sin-ventana")) a[n++] = argv[i];
      for (NSString *x in e) v[k++] = strdup([NSString stringWithFormat:@"%@=%@", x, e[x]].UTF8String);
      chdir(Codigo().fileSystemRepresentation);
      execve(a[0], (char *const *)a, (char *const *)v);
      perror("No se pudo abrir el motor");
      return 1;
    }
    NSApplication *app = NSApplication.sharedApplication;
    App *d = [App new];
    app.delegate = d;
    [app setActivationPolicy:NSApplicationActivationPolicyRegular];
    [app run];
  }
  return 0;
}
