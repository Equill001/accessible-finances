#import "ArchiveAppearance.h"
#import <objc/runtime.h>

// Copied from Accessibility Core mac/ArchiveAppearance.m (MIT), itself adapted from
// Accessible Archive native/ArchiveAppearance.m. Shares Archive's interface size preference.
static CFStringRef ArchiveSizeDomain(void) {
    return NSProcessInfo.processInfo.environment[@"ACCESSIBLE_FINANCES_SMOKE_TEST"]
        ? CFSTR("org.accessible-finances.smoke") : CFSTR("local.accessiblearchive.desktop");
}
static NSInteger lastPoints;

static NSString *const SizeKey=@"ArchiveInterfacePoints";
static NSString *const SizeChanged=@"AccessibleArchiveInterfaceSizeChanged";
static char OriginalFont, HeightLimit, WidthLimit, HorizontalRow;
static CGFloat clamp(CGFloat n, CGFloat low, CGFloat high) { return MAX(low,MIN(high,n)); }

// Standard AppKit button bezels use a fixed title baseline even with a much larger font.
// Keep NSButton's native input, action and accessibility behavior and draw its full hit area.
@implementation ArchiveActionButton
- (void)drawRect:(NSRect)dirty {
    NSRect bounds=NSInsetRect(self.bounds,1.5,1.5);
    NSBezierPath *shape=[NSBezierPath bezierPathWithRoundedRect:bounds xRadius:9 yRadius:9];
    [[NSColor colorWithWhite:self.highlighted ? 0.38 : 0.17 alpha:1] setFill]; [shape fill];
    [[NSColor colorWithWhite:self.enabled ? 0.82 : 0.52 alpha:1] setStroke]; shape.lineWidth=1.5; [shape stroke];
    NSMutableParagraphStyle *paragraph=[NSMutableParagraphStyle new];
    paragraph.alignment=NSTextAlignmentCenter; paragraph.lineBreakMode=NSLineBreakByTruncatingTail;
    NSDictionary *attributes=@{NSFontAttributeName:self.font ?: [NSFont boldSystemFontOfSize:24],
        NSForegroundColorAttributeName:self.enabled ? NSColor.whiteColor : NSColor.lightGrayColor,
        NSParagraphStyleAttributeName:paragraph};
    CGFloat height=ceil([self.title sizeWithAttributes:attributes].height);
    NSRect title=NSMakeRect(NSMinX(bounds)+8,round(NSMidY(bounds)-height/2),MAX(0,NSWidth(bounds)-16),height);
    [self.title drawInRect:title withAttributes:attributes];
}
- (void)drawFocusRingMask {
    [[NSBezierPath bezierPathWithRoundedRect:NSInsetRect(self.bounds,1,1) xRadius:9 yRadius:9] fill];
}
- (NSRect)focusRingMaskBounds { return self.bounds; }
@end

static void styleMenu(NSMenu *menu, CGFloat points) {
    menu.font=[NSFont boldSystemFontOfSize:points];
    for (NSMenuItem *item in menu.itemArray) {
        if (item.submenu) styleMenu(item.submenu,points);
    }
}

static void styleView(NSView *v, CGFloat points) {
    if ([v isKindOfClass:NSStackView.class]) ((NSStackView *)v).spacing=MAX(10,points*0.55);
    if ([v isKindOfClass:NSControl.class] || [v isKindOfClass:NSTextView.class]) {
        id control=v;
        if ([v isKindOfClass:NSTextField.class]) [(NSTextField *)v setTextColor:NSColor.whiteColor];
        if ([v isKindOfClass:NSTextView.class]) {
            [(NSTextView *)v setTextColor:NSColor.whiteColor];
            [(NSTextView *)v setBackgroundColor:NSColor.blackColor];
        }
        NSFont *font=objc_getAssociatedObject(v,&OriginalFont);
        if (!font) {
            font=[control font] ?: [NSFont systemFontOfSize:13];
            objc_setAssociatedObject(v,&OriginalFont,font,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        }
        CGFloat size=points*MAX(1, font.pointSize/17.0);
        if ([v isKindOfClass:NSControl.class]) [control setControlSize:NSControlSizeLarge];
        NSFont *bold=[NSFont boldSystemFontOfSize:size];
        [control setFont:bold];
        if ([v isKindOfClass:NSTextView.class]) {
            NSTextView *text=(NSTextView *)v;
            NSMutableDictionary *attributes=[text.typingAttributes mutableCopy];
            attributes[NSFontAttributeName]=bold;
            attributes[NSForegroundColorAttributeName]=NSColor.whiteColor;
            text.typingAttributes=attributes;
            if(!text.editable) [ArchiveAppearance styleAnswer:text];
        } else if ([v isKindOfClass:NSTextField.class]) {
            NSTextField *field=(NSTextField *)v;
            if (field.placeholderString.length) {
                field.placeholderAttributedString=[[NSAttributedString alloc] initWithString:field.placeholderString
                    attributes:@{NSFontAttributeName:bold,NSForegroundColorAttributeName:NSColor.lightGrayColor}];
            }
            if (field.currentEditor) field.currentEditor.font=bold;
        }
        if ([v isKindOfClass:NSPopUpButton.class]) {
            styleMenu(((NSPopUpButton *)v).menu,points);
        } else if ([v isKindOfClass:NSButton.class] && ((NSButton *)v).bezelStyle==NSBezelStylePush) {
            ((NSButton *)v).bezelStyle=NSBezelStyleFlexiblePush;
        }
        if ([v isKindOfClass:NSButton.class] || ([v isKindOfClass:NSTextField.class] && [control isEditable])) {
            NSLayoutConstraint *height=objc_getAssociatedObject(v,&HeightLimit);
            if (!height) {
                height=[v.heightAnchor constraintGreaterThanOrEqualToConstant:1];
                height.priority=999; height.active=YES;
                objc_setAssociatedObject(v,&HeightLimit,height,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
            }
            height.constant=ceil(size*1.7);
        }
        if ([v isKindOfClass:NSButton.class] && ![v isKindOfClass:NSPopUpButton.class]) {
            NSButton *button=(NSButton *)v;
            if (button.title.length) {
                NSLayoutConstraint *width=objc_getAssociatedObject(v,&WidthLimit);
                if (!width) {
                    width=[v.widthAnchor constraintGreaterThanOrEqualToConstant:1];
                    width.priority=999; width.active=YES;
                    objc_setAssociatedObject(v,&WidthLimit,width,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
                }
                width.constant=ceil([button.title sizeWithAttributes:@{NSFontAttributeName:button.font}].width)+34;
            }
        }
        if (![v isKindOfClass:NSTableView.class]) return;
    }
    for (NSView *sub in v.subviews) styleView(sub,points);
}

static void fitRows(NSView *view, CGFloat width) {
    if ([view isKindOfClass:NSStackView.class]) {
        NSStackView *stack=(NSStackView *)view;
        NSNumber *horizontal=objc_getAssociatedObject(stack,&HorizontalRow);
        if (!horizontal) {
            horizontal=@(stack.orientation==NSUserInterfaceLayoutOrientationHorizontal);
            objc_setAssociatedObject(stack,&HorizontalRow,horizontal,OBJC_ASSOCIATION_RETAIN_NONATOMIC);
        }
        if (horizontal.boolValue) {
            CGFloat needed=0;
            for (NSView *item in stack.arrangedSubviews) {
                if (item.hidden) continue;
                CGFloat natural=item.fittingSize.width;
                if ([item isKindOfClass:NSTextField.class] && ((NSTextField *)item).editable) natural=MAX(120,MIN(225,natural));
                needed+=natural+stack.spacing;
            }
            BOOL wrap=needed-stack.spacing>width;
            stack.orientation=wrap?NSUserInterfaceLayoutOrientationVertical:NSUserInterfaceLayoutOrientationHorizontal;
            stack.alignment=wrap?NSLayoutAttributeLeading:NSLayoutAttributeCenterY;
        }
    }
    if ([view isKindOfClass:NSTextField.class] && ((NSTextField *)view).cell.wraps)
        ((NSTextField *)view).preferredMaxLayoutWidth=width;
    for (NSView *child in view.subviews) fitRows(child,width);
}

@interface AAInterfaceScroll : NSScrollView
@property NSSize design;
@property BOOL sizing;
- (void)updateSize;
@end
@implementation AAInterfaceScroll
- (void)updateSize {
    styleView(self.documentView,ArchiveAppearance.points);
    NSWindow *w=self.window;
    if (w) {
        NSScreen *screen=w.screen ?: NSScreen.mainScreen;
        NSRect allowed=NSInsetRect(screen.visibleFrame,8,8);
        CGFloat scale=ArchiveAppearance.points/16.0;
        NSRect desired=[w frameRectForContentRect:NSMakeRect(0,0,self.design.width*scale,self.design.height*scale)];
        desired.size.width=MIN(NSWidth(desired),NSWidth(allowed));
        desired.size.height=MIN(NSHeight(desired),NSHeight(allowed));
        desired.origin.x=clamp(NSMinX(w.frame),NSMinX(allowed),NSMaxX(allowed)-NSWidth(desired));
        desired.origin.y=clamp(NSMaxY(w.frame)-NSHeight(desired),NSMinY(allowed),NSMaxY(allowed)-NSHeight(desired));
        [w setFrame:desired display:YES];
    }
    [self tile];
    [self.documentView scrollPoint:NSMakePoint(0,self.documentView.isFlipped ? 0 : NSMaxY(self.documentView.bounds))];
    if ([w.firstResponder isKindOfClass:NSView.class]) {
        NSView *focus=(NSView *)w.firstResponder;
        if ([focus isDescendantOf:self.documentView]) [focus scrollRectToVisible:focus.visibleRect];
    }
}
- (void)tile {
    [super tile];
    if (self.sizing || !self.documentView || self.design.width<1) return;
    self.sizing=YES;
    NSView *page=self.documentView;
    NSSize viewport=self.contentView.bounds.size;
    if (viewport.width<1) { self.sizing=NO; return; }
    CGFloat width=viewport.width, height=viewport.height;
    fitRows(page,MAX(120,width-44));
    if (!NSEqualSizes(page.frame.size,NSMakeSize(width,height))) [page setFrameSize:NSMakeSize(width,height)];
    [page layoutSubtreeIfNeeded];
    for (NSView *item in page.subviews) if ([item isKindOfClass:NSStackView.class]) {
        NSSize natural=item.fittingSize;
        height=MAX(height,natural.height+42);
    }
    if (!NSEqualSizes(page.frame.size,NSMakeSize(width,height))) [page setFrameSize:NSMakeSize(ceil(width),ceil(height))];
    self.sizing=NO;
}
- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }
@end

@interface AASizeControl : NSStackView
@property(strong) NSSlider *slider;
@property(strong) NSTextField *valueLabel;
@end
@implementation AASizeControl
- (void)change:(NSSlider *)sender { [ArchiveAppearance setPoints:lround(sender.doubleValue)]; }
- (void)refresh {
    self.slider.integerValue=ArchiveAppearance.points;
    self.valueLabel.stringValue=[NSString stringWithFormat:@"%ld pt",(long)ArchiveAppearance.points];
    [self.slider setAccessibilityValueDescription:self.valueLabel.stringValue];
}
- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }
@end

@implementation ArchiveAppearance
+ (void)styleSheet:(NSWindow *)window {
    window.appearance=[NSAppearance appearanceNamed:NSAppearanceNameAccessibilityHighContrastDarkAqua];
}
+ (void)styleAnswer:(NSTextView *)view {
    NSString *s=view.string;
    if(!s.length)return;
    CGFloat size=[self points];
    [view.textStorage addAttribute:NSFontAttributeName value:[NSFont boldSystemFontOfSize:size] range:NSMakeRange(0,s.length)];
    NSRegularExpression *markers=[NSRegularExpression regularExpressionWithPattern:@"(?m)\\*\\*[^*\n]+\\*\\*|^#{1,6} [^\n]+" options:0 error:nil];
    for(NSTextCheckingResult *m in [markers matchesInString:s options:0 range:NSMakeRange(0,s.length)])
        [view.textStorage addAttribute:NSFontAttributeName value:[NSFont systemFontOfSize:size] range:m.range];
}
+ (NSInteger)points {
    NSNumber *value=CFBridgingRelease(CFPreferencesCopyAppValue((__bridge CFStringRef)SizeKey, ArchiveSizeDomain()));
    return [value isKindOfClass:NSNumber.class] && value.integerValue ? clamp(value.integerValue,20,36) : 24;
}
+ (void)refreshSharedSize {
    CFPreferencesAppSynchronize(ArchiveSizeDomain());
    NSInteger points=self.points;
    if (points==lastPoints) return;
    lastPoints=points;
    styleMenu(NSApp.mainMenu,points);
    [NSNotificationCenter.defaultCenter postNotificationName:SizeChanged object:nil];
}
+ (void)setPoints:(NSInteger)points {
    CFPreferencesSetAppValue((__bridge CFStringRef)SizeKey, (__bridge CFNumberRef)@(clamp(points,20,36)), ArchiveSizeDomain());
    [self refreshSharedSize];
}
+ (NSView *)sizeControl {
    AASizeControl *box=[AASizeControl new];
    box.orientation=NSUserInterfaceLayoutOrientationHorizontal;
    box.slider=[NSSlider sliderWithValue:self.points minValue:20 maxValue:36 target:box action:@selector(change:)];
    box.slider.numberOfTickMarks=9; box.slider.allowsTickMarkValuesOnly=YES;
    [box.slider.widthAnchor constraintGreaterThanOrEqualToConstant:185].active=YES;
    [box.slider setAccessibilityLabel:@"Interface size"];
    [box.slider setAccessibilityHelp:@"Use the arrow keys to set the interface size shared by Archive, Core and Finances."];
    box.valueLabel=[NSTextField labelWithString:@""];
    [box addArrangedSubview:[NSTextField labelWithString:@"Interface size"]];
    [box addArrangedSubview:box.slider]; [box addArrangedSubview:box.valueLabel]; [box refresh];
    [NSNotificationCenter.defaultCenter addObserver:box selector:@selector(refresh) name:SizeChanged object:nil];
    return box;
}
+ (void)prepareWindow:(NSWindow *)window {
    if (!window || [window.contentView isKindOfClass:AAInterfaceScroll.class]) return;
    NSView *page=window.contentView;
    NSSize base=page.bounds.size;
    styleMenu(NSApp.mainMenu,self.points);
    window.appearance=[NSAppearance appearanceNamed:NSAppearanceNameAccessibilityHighContrastDarkAqua];
    window.backgroundColor=NSColor.blackColor;
    AAInterfaceScroll *viewport=[[AAInterfaceScroll alloc] initWithFrame:page.bounds];
    viewport.design=base; viewport.hasVerticalScroller=YES; viewport.hasHorizontalScroller=YES;
    viewport.autohidesScrollers=YES; viewport.backgroundColor=NSColor.blackColor;
    window.contentView=viewport; viewport.documentView=page;
    window.contentMinSize=NSMakeSize(MIN(560,base.width),MIN(360,base.height));
    NSScreen *screen=window.screen ?: NSScreen.mainScreen;
    NSRect available=screen.visibleFrame;
    CGFloat scale=self.points/16.0;
    [window setContentSize:NSMakeSize(MIN(base.width*scale,available.size.width-24),MIN(base.height*scale,available.size.height-50))];
    [viewport updateSize]; [window center];
    [page scrollPoint:NSMakePoint(0,page.isFlipped?0:NSMaxY(page.bounds))];
    [NSNotificationCenter.defaultCenter addObserver:viewport selector:@selector(updateSize) name:SizeChanged object:nil];
}
@end
