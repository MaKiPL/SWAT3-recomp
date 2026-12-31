#import <Cocoa/Cocoa.h>
int main(){@autoreleasepool{
 NSApplication *app=[NSApplication sharedApplication];
 [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
 [app finishLaunching];
 NSAlert *a=[NSAlert new];
 a.messageText=@"SWAT 3 — lokalny test ARM64";
 a.informativeText=@"Wpisz swój klucz CD w pięciu polach bez kresek. Zostanie przekazany lokalnie do kodu gry. Test przechowuje dane wyłącznie w pamięci procesu.";
 [a addButtonWithTitle:@"Uruchom"];[a addButtonWithTitle:@"Anuluj"];
 NSView *v=[[NSView alloc]initWithFrame:NSMakeRect(0,0,490,34)];
 NSMutableArray *fields=[NSMutableArray array];
 for(int i=0;i<5;i++){
  NSSecureTextField *f=[[NSSecureTextField alloc]initWithFrame:NSMakeRect(i*98,2,94,28)];
  [v addSubview:f];[fields addObject:f];
 }
 a.accessoryView=v;[a.window setInitialFirstResponder:fields[0]];
 [app activateIgnoringOtherApps:YES];[a.window setLevel:NSFloatingWindowLevel];
 if([a runModal]!=NSAlertFirstButtonReturn)return 2;
 NSMutableArray *values=[NSMutableArray array];
 for(NSSecureTextField *f in fields){
  if(!f.stringValue.length || f.stringValue.length>32 || ![f.stringValue canBeConvertedToEncoding:NSASCIIStringEncoding])return 3;
  [values addObject:f.stringValue];
 }
 [[NSFileHandle fileHandleWithStandardOutput] writeData:[NSJSONSerialization dataWithJSONObject:values options:0 error:nil]];
 return 0;
}}
