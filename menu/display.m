#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#import <CoreGraphics/CoreGraphics.h>
#import <QuartzCore/CAMetalLayer.h>
static NSWindow *win;
static CAMetalLayer *layer;
static id<MTLCommandQueue> queue;
static int W,H;
static BOOL mouseCaptured;
static double mouseDX, mouseDY;
static int mouseCenterX, mouseCenterY;
static CFTimeInterval captureUntil;

static void release_mouse(void) {
    if (!mouseCaptured) return;
    CGAssociateMouseAndMouseCursorPosition(true);
    [NSCursor unhide];
    mouseCaptured = NO;
    mouseDX = mouseDY = 0;
}

// Gameplay renews capture while it reads the camera position. Release if the
// camera stops polling or the game window loses focus.
int set_relative_mouse(int enabled, int x, int y) {
    if (!enabled) {
        release_mouse();
        return 0;
    }
    if (!win.isKeyWindow || !NSApp.isActive) {
        release_mouse();
        return 0;
    }
    const BOOL wasCaptured = mouseCaptured;
    if (!mouseCaptured) {
        if (CGAssociateMouseAndMouseCursorPosition(false) != kCGErrorSuccess) return 0;
        [NSCursor hide];
        mouseCaptured = YES;
        mouseDX = mouseDY = 0;
        NSRect bounds = win.contentView.bounds;
        NSPoint center = [win.contentView convertPoint:NSMakePoint(NSMidX(bounds),NSMidY(bounds))
                                                 toView:nil];
        center = [win convertPointToScreen:center];
        CGWarpMouseCursorPosition(CGPointMake(center.x,CGDisplayBounds(CGMainDisplayID()).size.height-center.y));
    }
    mouseCenterX = x;
    mouseCenterY = y;
    captureUntil = CACurrentMediaTime() + 0.35;
    return wasCaptured ? 1 : 2;
}

// A camera read consumes movement. An idle mouse reports the center again.
void read_relative_mouse(int *position) {
    int dx = (int)mouseDX;
    int dy = (int)mouseDY;
    position[0] = mouseCenterX + dx;
    position[1] = mouseCenterY + dy;
    mouseDX -= dx;
    mouseDY -= dy;
}

static void update_capture(void) {
    if (mouseCaptured && (!win.isKeyWindow || !NSApp.isActive ||
                          CACurrentMediaTime() >= captureUntil)) release_mouse();
}

int frame(const uint16_t *src,int w,int h) {
 @autoreleasepool {
 if(!win){
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    [NSApp finishLaunching];
    win=[[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,w,h) styleMask:NSWindowStyleMaskTitled|NSWindowStyleMaskClosable backing:NSBackingStoreBuffered defer:NO];
    win.releasedWhenClosed=NO;
    win.title=@"SWAT 3 • Metal";
    win.acceptsMouseMovedEvents=YES;
    layer=[CAMetalLayer layer];
    layer.device=MTLCreateSystemDefaultDevice();
    queue=[layer.device newCommandQueue];
    if(!queue)return -1;
    layer.framebufferOnly=NO;
    win.contentView.wantsLayer=YES;
    win.contentView.layer=layer;
    NSNotificationCenter *notifications = NSNotificationCenter.defaultCenter;
    [notifications addObserverForName:NSWindowDidResignKeyNotification object:win queue:nil
                           usingBlock:^(NSNotification *note) { release_mouse(); }];
    [notifications addObserverForName:NSApplicationDidResignActiveNotification object:NSApp queue:nil
                           usingBlock:^(NSNotification *note) { release_mouse(); }];
    [notifications addObserverForName:NSWindowWillCloseNotification object:win queue:nil
                           usingBlock:^(NSNotification *note) { release_mouse(); }];
    [win center]; [win makeKeyAndOrderFront:nil]; [NSApp activateIgnoringOtherApps:YES];
 }
 if(w!=W||h!=H){
    W=w;H=h;[win setContentSize:NSMakeSize(w,h)];
    layer.drawableSize=CGSizeMake(w,h);
 }
 id<CAMetalDrawable> draw=[layer nextDrawable];
 if(!draw)return 0;
 int pitch=(4*w+255)&~255;
 id<MTLBuffer> data=[layer.device newBufferWithLength:pitch*h options:MTLResourceStorageModeShared];
 for(int y=0;y<h;y++){
    uint32_t *dst=(uint32_t*)((char*)data.contents+y*pitch);
    for(int x=0;x<w;x++){
        unsigned v=*src++;
        dst[x]=0xff000000|(((v>>11)*255/31)<<16)|((((v>>5)&63)*255/63)<<8)|((v&31)*255/31);
    }
 }
 id<MTLCommandBuffer> cb=[queue commandBuffer];
 id<MTLBlitCommandEncoder> enc=[cb blitCommandEncoder];
 [enc copyFromBuffer:data sourceOffset:0 sourceBytesPerRow:pitch sourceBytesPerImage:pitch*h sourceSize:MTLSizeMake(w,h,1) toTexture:draw.texture destinationSlice:0 destinationLevel:0 destinationOrigin:MTLOriginMake(0,0,0)];
 [enc endEncoding];[cb presentDrawable:draw];[cb commit];
 static CFTimeInterval start;
 static unsigned frames;
 CFTimeInterval now=CACurrentMediaTime();
 if(!start){start=now;frames=0;}
 else if(++frames && now-start>=1.0){
    win.title=[NSString stringWithFormat:@"SWAT 3 • Metal • %d×%d • %.1f FPS",w,h,frames/(now-start)];
    frames=0;start=now;
 }
 return 1;
 }
}
int poll_event(int *out){
 @autoreleasepool {
 if(!win)return 0;
 update_capture();
 if(!win.visible)return -1;
 NSEvent *e;
 while((e=[NSApp nextEventMatchingMask:NSEventMaskAny untilDate:NSDate.distantPast inMode:NSDefaultRunLoopMode dequeue:YES])){
    int m=0;
    BOOL capturedMotion=mouseCaptured && !e.window &&
       (e.type==NSEventTypeMouseMoved || e.type==NSEventTypeLeftMouseDragged ||
        e.type==NSEventTypeRightMouseDragged);
    if(e.window==win || capturedMotion)switch(e.type){
      case NSEventTypeMouseMoved:case NSEventTypeLeftMouseDragged:
      case NSEventTypeRightMouseDragged:m=512;break;
      case NSEventTypeLeftMouseDown:m=513;break;
      case NSEventTypeLeftMouseUp:m=514;break;
      case NSEventTypeRightMouseDown:m=516;break;
      case NSEventTypeRightMouseUp:m=517;break;
      case NSEventTypeKeyDown:case NSEventTypeKeyUp:
      {
        if(e.modifierFlags & NSEventModifierFlagCommand)break;
        int vk=0,scan=0;
        switch(e.keyCode){
#define KEY(mac,code,sc) case mac:vk=code;scan=sc;break
          KEY(53,27,1);KEY(36,13,28);KEY(49,32,57);KEY(48,9,15);
          KEY(13,'W',17);KEY(0,'A',30);KEY(1,'S',31);KEY(2,'D',32);
          KEY(12,'Q',16);KEY(14,'E',18);KEY(15,'R',19);KEY(3,'F',33);
          KEY(6,'Z',44);KEY(7,'X',45);KEY(8,'C',46);KEY(9,'V',47);
          KEY(123,37,75);KEY(124,39,77);KEY(125,40,80);KEY(126,38,72);
          KEY(122,0x70,0x3b);KEY(120,0x71,0x3c);KEY(99,0x72,0x3d);KEY(118,0x73,0x3e);
          KEY(96,0x74,0x3f);KEY(97,0x75,0x40);KEY(98,0x76,0x41);KEY(100,0x77,0x42);
          default:{
             NSString *ch=e.charactersIgnoringModifiers.uppercaseString;
             if(ch.length==1 && [ch characterAtIndex:0]<128)vk=[ch characterAtIndex:0];
          }
        }
        if(!vk)break;
        out[0]=e.type==NSEventTypeKeyDown?256:257;
        out[1]=vk;out[2]=1|(scan<<16)|(out[0]==257?0xc0000000:0);
        return 1;
      }
      default:break;
    }
    if (m && mouseCaptured) {
       if (m==512) {
          mouseDX=fmax(-32768-mouseCenterX,fmin(32767-mouseCenterX,mouseDX+e.deltaX));
          mouseDY=fmax(-32768-mouseCenterY,fmin(32767-mouseCenterY,mouseDY+e.deltaY));
       }
       out[0]=m;out[1]=NSEvent.pressedMouseButtons&3;
       out[2]=(int)((uint16_t)(mouseCenterX+(int)mouseDX) | ((uint32_t)(uint16_t)(mouseCenterY+(int)mouseDY)<<16));
       return 1;
    }
    NSPoint p=e.locationInWindow;
    if(m&&p.y>=0&&p.y<H&&p.x>=0&&p.x<W){
       out[0]=m;out[1]=NSEvent.pressedMouseButtons&3;
       out[2]=(int)p.x|((H-1-(int)p.y)<<16);return 1;
    }
    [NSApp sendEvent:e];
 }
 [NSApp updateWindows];return 0;
 }
}
int draw_text(uint16_t *pixels,int w,int h,int x,int y,const char *str,int len,int size,unsigned color,int *extent){
 @autoreleasepool {
 NSString *s=[[NSString alloc] initWithBytes:str length:len encoding:NSWindowsCP1252StringEncoding];
 if(!s)return 0;
 NSFont *font=[NSFont fontWithName:@"Arial" size:size] ?: [NSFont systemFontOfSize:size];
 NSDictionary *attrs=@{NSFontAttributeName:font,NSForegroundColorAttributeName:NSColor.whiteColor};
 NSSize dim=[s sizeWithAttributes:attrs];
 extent[0]=ceil(dim.width);extent[1]=ceil(dim.height);
 if(!pixels||!len)return 1;
 int width=extent[0]+2,height=extent[1]+2;
 if(width>8192||height>512)return 0;
 NSBitmapImageRep *im=[[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:width pixelsHigh:height bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:4*width bitsPerPixel:32];
 [NSGraphicsContext saveGraphicsState];
 NSGraphicsContext.currentContext=[NSGraphicsContext graphicsContextWithBitmapImageRep:im];
 [s drawAtPoint:NSMakePoint(0,2) withAttributes:attrs];
 [NSGraphicsContext restoreGraphicsState];
 unsigned short fg=((color&248)<<8)|((color>>5)&2016)|((color>>19)&31);
 for(int j=0;j<height;j++)for(int i=0;i<width;i++)
   if(x+i>=0&&x+i<w&&y+j>=0&&y+j<h&&im.bitmapData[4*(j*width+i)+3]>=100)pixels[(y+j)*w+x+i]=fg;
 return 1;
 }
}

// Source color key for DirectDraw RGB565. Preserve untouched pixels.
void keyed_copy(uint16_t *dst, const uint16_t *src, int width, int height,
                int dpitch, int spitch, unsigned low, unsigned high) {
    for(int y=0;y<height;y++,dst+=dpitch,src+=spitch) {
        for(int x=0;x<width;x++) {
            unsigned pixel=src[x];
            if(pixel<low || pixel>high) dst[x]=pixel;
        }
    }
}
