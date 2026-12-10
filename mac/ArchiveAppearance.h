#import <AppKit/AppKit.h>
@interface ArchiveActionButton : NSButton
@end

@interface ArchiveAppearance : NSObject
+ (void)styleAnswer:(NSTextView *)view;
+ (NSInteger)points;
+ (void)setPoints:(NSInteger)points;
+ (void)refreshSharedSize;
+ (void)styleSheet:(NSWindow *)window;
+ (void)prepareWindow:(NSWindow *)window;
+ (NSView *)sizeControl;
@end
