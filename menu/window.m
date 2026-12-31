#import <Cocoa/Cocoa.h>
int main(int argc,char **argv){@autoreleasepool{
    NSDictionary *d=[NSJSONSerialization JSONObjectWithData:[[NSFileHandle fileHandleWithStandardInput] readDataToEndOfFile] options:0 error:nil];
    if(!d)return 1;
    NSApplication *app=[NSApplication sharedApplication];
    [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [app finishLaunching];
    CGFloat height=[d[@"h"] doubleValue]*2.6;
    NSWindow *win=[[NSWindow alloc] initWithContentRect:NSMakeRect(0,0,[d[@"w"] doubleValue]*2.2,height) styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
    win.title=[d[@"title"] stringByAppendingString:@"  ·  ARM64 startup test"];
    NSButton *cancel=nil;
    for(NSArray *row in d[@"controls"]){
        NSRect rect=NSMakeRect([row[2] doubleValue]*2.2,height-([row[3] doubleValue]+[row[5] doubleValue])*2.6,[row[4] doubleValue]*2.2,[row[5] doubleValue]*2.6);
        NSView *v=nil;
        if([row[0] intValue]==128){
            NSButton *b=[NSButton buttonWithTitle:row[6] target:app action:@selector(stopModal)];
            b.enabled=[row[1] intValue]==2;
            if(b.enabled)cancel=b;
            v=b;
        }else if([row[0] intValue]==129){
            NSTextField *f=[[NSTextField alloc] init];f.enabled=NO;v=f;
        }else if([row[6] isKindOfClass:NSString.class]){
            v=[NSTextField wrappingLabelWithString:row[6]];
        }else v=[NSImageView imageViewWithImage:[NSImage imageNamed:NSImageNameInfo]];
        v.frame=rect;[win.contentView addSubview:v];
    }
    if(!cancel)return 3;
    [win center];[win makeKeyAndOrderFront:nil];[win orderFrontRegardless];
    __block BOOL visible=NO;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW,1500*NSEC_PER_MSEC),dispatch_get_main_queue(),^{
        visible=win.isVisible && win.windowNumber>0 && win.contentView.subviews.count==9;
        [cancel performClick:nil];
    });
    [app runModalForWindow:win];[win orderOut:nil];
    return visible?0:4;
}}
